"""Spike Detection Engine (Role 5): deviation from the moving-average background.

Unit tests run everywhere; the database test needs PostgreSQL from
docker-compose with migrations applied (it is skipped otherwise).
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.services.incident_service import SPIKE_MIN_HISTORY, spike_ratio

WARNING = Decimal("25")


def test_missing_value_is_ignored():
    assert spike_ratio(None, Decimal("10"), 24, WARNING) is None


def test_not_enough_history_is_not_a_spike():
    assert spike_ratio(Decimal("90"), Decimal("10"), SPIKE_MIN_HISTORY - 1, WARNING) == 0


def test_value_below_warning_is_not_a_spike():
    # 4x the background, but still clean air.
    assert spike_ratio(Decimal("20"), Decimal("5"), 24, WARNING) == 0


def test_ratio_to_background():
    assert spike_ratio(Decimal("40"), Decimal("5"), 24, WARNING) == Decimal("8.00")


def test_zero_background_does_not_divide_by_zero():
    assert spike_ratio(Decimal("30"), Decimal("0"), 24, WARNING) == Decimal("30.00")


@pytest.fixture()
def db_station():
    try:
        from sqlalchemy import text
        from app.database import SessionLocal, engine
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM threshold_standards LIMIT 1"))
    except Exception as exc:  # pragma: no cover - depends on local setup
        pytest.skip(f"database is not available: {exc}")

    from app.models import AirQualityRecord, MonitoringStation, PollutionIncident, ThresholdStandard
    with SessionLocal() as session:
        if session.query(ThresholdStandard).count() < 4:
            pytest.skip("threshold standards are not seeded")
        station = MonitoringStation(
            name=f"Spike test {uuid.uuid4().hex[:8]}",
            latitude=Decimal("50.00000"),
            longitude=Decimal("30.00000"),
            is_active=False,
        )
        session.add(station)
        session.commit()
        station_id = station.id

    yield station_id

    with SessionLocal() as session:
        session.query(PollutionIncident).filter_by(station_id=station_id).delete()
        session.query(AirQualityRecord).filter_by(station_id=station_id).delete()
        session.query(MonitoringStation).filter_by(id=station_id).delete()
        session.commit()


def test_spike_below_critical_threshold_creates_incident(db_station):
    from app.database import SessionLocal
    from app.models import PollutionIncident
    from app.services.incident_service import detect_incidents
    from app.services.record_writer import save_records

    start = datetime(2026, 11, 2, tzinfo=timezone.utc)
    # 24 clean hours around 5 µg/m³, a 3-hour jump to 40, then back to 5.
    pm2_5 = [5] * 24 + [40, 42, 38] + [5] * 3
    save_records([
        {
            "station_id": db_station,
            "recorded_at": start + timedelta(hours=hour),
            "pm2_5": Decimal(value),
            "pm10": Decimal("10"),
            "no2": Decimal("10"),
            "o3": Decimal("10"),
            "co": Decimal("100"),
            "aqi": 10,
        }
        for hour, value in enumerate(pm2_5)
    ])

    first = detect_incidents(station_ids=[db_station])
    again = detect_incidents(station_ids=[db_station])

    with SessionLocal() as session:
        incidents = session.query(PollutionIncident).filter_by(station_id=db_station).all()

    # 40-42 µg/m³ is below the critical PM2.5 threshold, so only the spike fires.
    assert [i.pollutant for i in incidents] == ["spike_pm2_5"]
    spike = incidents[0]
    assert spike.detected_at == start + timedelta(hours=24)
    assert spike.resolved_at == start + timedelta(hours=27)
    assert spike.measured_value >= Decimal("7")
    assert spike.threshold_value == Decimal("2.00")
    assert first["created"] == 1 and again["created"] == 0
