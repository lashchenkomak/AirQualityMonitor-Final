from datetime import datetime, timedelta, timezone
from pathlib import Path
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import os

from mako.lookup import TemplateLookup
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.labels import incident_values, pollutant_name
from app.models.incident import PollutionIncident
from app.models.notification_queue import NotificationQueueItem
from app.models.station import MonitoringStation
from app.models.subscription import UserStationSubscription
from app.models.user import User
from app.timeutils import format_local

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
lookup = TemplateLookup(directories=[str(TEMPLATES_DIR)], input_encoding="utf-8")

DEFAULT_MAX_ITER = int(os.getenv("EMAIL_MAX_ITER", "5"))
RETRY_DELAY_MINUTES = int(os.getenv("EMAIL_RETRY_MINUTES", "10"))


# Standard e-mail is sent only for dangerous pollution: an exceedance of a
# critical threshold (Role 5 creates these incidents at critical_threshold)
# or smog. Anomalous spikes (spike_*) are shown in the incident log but do
# not mean the air is dangerous, so they do not trigger this e-mail.
NOTIFIABLE_POLLUTANTS = ("pm2_5", "pm10", "no2", "o3", "smog")


def is_dangerous_incident(incident: PollutionIncident) -> bool:
    if incident.pollutant not in NOTIFIABLE_POLLUTANTS:
        return False
    return incident.pollutant == "smog" or incident.measured_value >= incident.threshold_value


def _active_dangerous_incidents(session: Session, station_id: int) -> list[PollutionIncident]:
    incidents = session.scalars(
        select(PollutionIncident)
        .where(
            PollutionIncident.station_id == station_id,
            PollutionIncident.resolved_at.is_(None),
            PollutionIncident.pollutant.in_(NOTIFIABLE_POLLUTANTS),
        )
        .order_by(PollutionIncident.detected_at, PollutionIncident.id)
    ).all()
    return [incident for incident in incidents if is_dangerous_incident(incident)]


def _incident_rows(incidents: list[PollutionIncident]) -> list[dict]:
    rows = []
    for incident in incidents:
        value, threshold = incident_values(
            incident.pollutant, incident.measured_value, incident.threshold_value
        )
        rows.append({
            "name": pollutant_name(incident.pollutant),
            "value": value,
            "threshold": threshold,
            "detected_at": format_local(incident.detected_at),
        })
    return rows


def enqueue_incident_notifications(
    session: Session,
    incident: PollutionIncident,
    max_iter: int = DEFAULT_MAX_ITER,
) -> int:
    """Put one e-mail per subscriber into the queue for a dangerous incident.

    One pollution episode = one letter: if a subscriber already has a letter
    for any still-active dangerous incident of the same station (for example
    PM2.5 is reported and then PM10 and smog join the same episode), no new
    letter is queued. The letter lists all active dangerous incidents of the
    station. The (incident_id, recipient_email) pair is unique in PostgreSQL,
    so repeated runs cannot queue the same letter twice.
    """
    if not is_dangerous_incident(incident):
        return 0

    subscribers = session.execute(
        select(User)
        .join(UserStationSubscription, UserStationSubscription.user_id == User.id)
        .where(
            UserStationSubscription.station_id == incident.station_id,
            UserStationSubscription.email_enabled.is_(True),
        )
    ).scalars().all()
    if not subscribers:
        return 0

    episode = _active_dangerous_incidents(session, incident.station_id)
    if incident not in episode:
        episode.append(incident)
    episode_ids = [item.id for item in episode]
    station = session.get(MonitoringStation, incident.station_id)
    station_name = station.name if station else f"#{incident.station_id}"

    template = lookup.get_template("incident_alert.html.mako")
    rows = _incident_rows(episode)
    now = datetime.now(timezone.utc)
    enqueued = 0

    for user in subscribers:
        already_notified = session.scalar(
            select(NotificationQueueItem.id).where(
                NotificationQueueItem.recipient_email == user.email,
                NotificationQueueItem.incident_id.in_(episode_ids),
            ).limit(1)
        )
        if already_notified is not None:
            continue

        statement = (
            insert(NotificationQueueItem)
            .values(
                incident_id=incident.id,
                recipient_email=user.email,
                subject=f"[AirQualityMonitor] Небезпечне забруднення: {station_name}",
                body=template.render(user=user, station_name=station_name, incidents=rows),
                attempts=0,
                max_iter=max_iter,
                next_attempt_at=now,
                status="pending",
            )
            .on_conflict_do_nothing(constraint="uq_notification_incident_recipient")
            .returning(NotificationQueueItem.id)
        )
        if session.scalar(statement) is not None:
            enqueued += 1

    return enqueued


def enqueue_pending_notifications(
    session: Session,
    station_ids: list[int] | None = None,
) -> int:
    """Queue letters for every active dangerous incident that has none yet.

    This is not limited to incidents created in the current run, so an
    incident whose letter was not queued because of an earlier failure is
    picked up again on the next run (recovery).
    """
    stmt = select(PollutionIncident).where(
        PollutionIncident.resolved_at.is_(None),
        PollutionIncident.pollutant.in_(NOTIFIABLE_POLLUTANTS),
    )
    if station_ids:
        stmt = stmt.where(PollutionIncident.station_id.in_(station_ids))

    incidents = session.scalars(
        stmt.order_by(
            PollutionIncident.station_id,
            # smog first: the most informative letter for the episode
            (PollutionIncident.pollutant != "smog"),
            PollutionIncident.detected_at,
            PollutionIncident.id,
        )
    ).all()

    total = 0
    for incident in incidents:
        total += enqueue_incident_notifications(session, incident)
    return total


def send_via_smtp(item: NotificationQueueItem) -> None:
    smtp_host = os.environ["SMTP_HOST"]          # например, smtp.gmail.com
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.environ["SMTP_USER"]          # ваш email
    smtp_password = os.environ["SMTP_PASSWORD"]  # App Password для Gmail
    mail_from = os.getenv("MAIL_FROM", smtp_user)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = item.subject
    msg["From"] = mail_from
    msg["To"] = item.recipient_email
    msg.attach(MIMEText(item.body, "html", "utf-8"))

    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(smtp_user, smtp_password)
        server.sendmail(mail_from, [item.recipient_email], msg.as_string())


def process_next_queued_email(session: Session) -> bool:
    now = datetime.now(timezone.utc)

    item = session.scalar(
        select(NotificationQueueItem)
        .where(
            NotificationQueueItem.status == "pending",
            NotificationQueueItem.attempts < NotificationQueueItem.max_iter,
            NotificationQueueItem.next_attempt_at <= now,
        )
        .order_by(NotificationQueueItem.next_attempt_at, NotificationQueueItem.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )

    if item is None:
        return False

    try:
        send_via_smtp(item)
        item.status = "sent"
        item.sent_at = datetime.now(timezone.utc)
        item.last_error = None
    except Exception as exc:
        item.attempts += 1
        item.last_error = str(exc)[:2000]
        if item.attempts >= item.max_iter:
            item.status = "failed"
        else:
            item.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=RETRY_DELAY_MINUTES)

    # Сесія створена з autoflush=False: без flush наступний SELECT у тому ж
    # тіку знову побачить цей лист як "pending" і надішле його повторно.
    session.flush()
    return True


def run_queue_tick(batch_size: int = 10) -> int:
    sent_or_processed = 0
    with SessionLocal() as session:
        for _ in range(batch_size):
            handled = process_next_queued_email(session)
            if not handled:
                break
            sent_or_processed += 1
        session.commit()
    return sent_or_processed