"""E-mail notifications (Role 6) on top of incident detection (Role 5).

Needs PostgreSQL (see tests/conftest.py); skipped otherwise.
"""

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

UTC = timezone.utc
START = datetime(2026, 11, 2, tzinfo=UTC)


def _queue(emails):
    from sqlalchemy import select
    from app.database import SessionLocal
    from app.models import NotificationQueueItem, PollutionIncident
    with SessionLocal() as s:
        return s.execute(
            select(NotificationQueueItem, PollutionIncident.pollutant)
            .join(PollutionIncident, PollutionIncident.id == NotificationQueueItem.incident_id)
            .where(NotificationQueueItem.recipient_email.in_(emails))
        ).all()


def _incidents(station_id):
    from app.database import SessionLocal
    from app.models import PollutionIncident
    with SessionLocal() as s:
        return sorted(i.pollutant for i in s.query(PollutionIncident).filter_by(station_id=station_id))


def test_warning_level_creates_no_incident_and_no_email(factory):
    from app.services.incident_notification_hook import run_detection_and_enqueue
    station = factory.station()
    email = factory.subscriber(station)
    # PM2.5 = 30: above warning (25) but below critical (50).
    factory.measurements(station, START, [30] * 30)

    run_detection_and_enqueue(station_ids=[station])

    assert _incidents(station) == []
    assert _queue([email]) == []


def test_critical_level_sends_one_email_per_subscriber(factory):
    from app.services.incident_notification_hook import run_detection_and_enqueue
    station = factory.station()
    first = factory.subscriber(station)
    second = factory.subscriber(station)
    disabled = factory.subscriber(station, email_enabled=False)
    factory.measurements(station, START, [10] * 24 + [70] * 4)

    result = run_detection_and_enqueue(station_ids=[station])
    again = run_detection_and_enqueue(station_ids=[station])

    # The jump 10 -> 70 is also an anomalous spike; it must not add letters.
    assert _incidents(station) == ["pm2_5", "spike_pm2_5"]
    assert result["enqueued_emails"] == 2 and again["enqueued_emails"] == 0
    assert sorted(item.recipient_email for item, _ in _queue([first, second, disabled])) == sorted([first, second])


def test_smog_episode_sends_a_single_letter(factory):
    from app.services.incident_notification_hook import run_detection_and_enqueue
    station = factory.station()
    email = factory.subscriber(station)
    # PM2.5 and PM10 above critical at the same time -> pm2_5, pm10 and smog incidents.
    factory.measurements(station, START, [10] * 24 + [70] * 4, pm10=[20] * 24 + [130] * 4)

    run_detection_and_enqueue(station_ids=[station])

    assert {"pm2_5", "pm10", "smog"} <= set(_incidents(station))
    queued = _queue([email])
    assert len(queued) == 1
    item, pollutant = queued[0]
    assert pollutant == "smog"
    assert "Смог" in item.body and "PM10" in item.body and "PM2.5" in item.body


def test_anomalous_spike_is_logged_but_not_emailed(factory):
    from app.services.incident_notification_hook import run_detection_and_enqueue
    station = factory.station()
    email = factory.subscriber(station)
    # Background 10, jump to 30 (x3): a spike, but far below critical 50.
    factory.measurements(station, START, [10] * 24 + [30] * 3)

    run_detection_and_enqueue(station_ids=[station])

    assert _incidents(station) == ["spike_pm2_5"]
    assert _queue([email]) == []


def test_failure_while_queuing_rolls_back_and_next_run_recovers(factory):
    import app.services.notification_service as ns
    from app.services.incident_notification_hook import run_detection_and_enqueue
    station = factory.station()
    email = factory.subscriber(station)
    factory.measurements(station, START, [10] * 24 + [70] * 4)

    with patch.object(ns.lookup, "get_template", side_effect=RuntimeError("template broken")):
        with pytest.raises(RuntimeError):
            run_detection_and_enqueue(station_ids=[station])

    # Incident and letter are committed together, so nothing was half-saved.
    assert _incidents(station) == []
    assert _queue([email]) == []

    run_detection_and_enqueue(station_ids=[station])
    assert "pm2_5" in _incidents(station)
    assert len(_queue([email])) == 1


def test_incident_without_letter_is_picked_up_later(factory):
    from app.services.incident_notification_hook import run_detection_and_enqueue
    from app.services.incident_service import detect_incidents
    station = factory.station()
    email = factory.subscriber(station)
    factory.measurements(station, START, [10] * 24 + [70] * 4)

    # Detection alone (e.g. the old code path or a crash before queuing).
    detect_incidents(station_ids=[station])
    assert _queue([email]) == []

    run_detection_and_enqueue(station_ids=[station])
    assert len(_queue([email])) == 1


def test_database_rejects_duplicate_letter(factory):
    from sqlalchemy.exc import IntegrityError
    from app.database import SessionLocal
    from app.models import NotificationQueueItem, PollutionIncident
    from app.services.incident_notification_hook import run_detection_and_enqueue
    station = factory.station()
    email = factory.subscriber(station)
    factory.measurements(station, START, [10] * 24 + [70] * 4)
    run_detection_and_enqueue(station_ids=[station])

    with SessionLocal() as s:
        incident = s.query(PollutionIncident).filter_by(station_id=station, pollutant="pm2_5").one()
        s.add(NotificationQueueItem(
            incident_id=incident.id, recipient_email=email, subject="dup", body="dup",
        ))
        with pytest.raises(IntegrityError):
            s.commit()
