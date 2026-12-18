import logging

from app.database import SessionLocal
from app.services.incident_service import detect_incidents
from app.services.notification_service import enqueue_pending_notifications

logger = logging.getLogger(__name__)


def run_detection_and_enqueue(station_ids: list[int] | None = None) -> dict:
    """Detect incidents (Role 5) and queue e-mails (Role 6) in one transaction.

    Incidents and their letters are committed together: if queuing a letter
    fails, the incident changes are rolled back too and the next run repeats
    both. In addition, every active dangerous incident without a letter is
    queued on each run, so nothing is lost even if a letter was skipped.
    """
    with SessionLocal() as session:
        try:
            stats = detect_incidents(station_ids=station_ids, session=session)
            enqueued_emails = enqueue_pending_notifications(session, station_ids)
            session.commit()
        except Exception:
            session.rollback()
            logger.exception(
                "Incident detection / e-mail queue failed, changes rolled back "
                "(stations=%s)", station_ids,
            )
            raise

    return {
        "incident_stats": stats,
        "enqueued_emails": enqueued_emails,
    }
