"""Shared fixtures for tests that need PostgreSQL.

They use the database from .env (docker-compose + `alembic upgrade head`)
and are skipped when it is not available. Every test works with its own
temporary station and removes all rows it created.
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest


@pytest.fixture()
def db_ready():
    try:
        from sqlalchemy import text
        from app.database import engine
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM daily_pollution_summaries LIMIT 1"))
            seeded = conn.execute(text("SELECT count(*) FROM threshold_standards")).scalar()
    except Exception as exc:  # pragma: no cover - depends on local setup
        pytest.skip(f"database is not available: {exc}")
    if seeded < 4:
        pytest.skip("threshold standards are not seeded (python -m scripts.seed_thresholds)")


def _cleanup(station_ids, emails):
    from sqlalchemy import delete, select
    from app.database import SessionLocal
    from app.models import (
        AirQualityRecord, DailyPollutionSummary, ExportJob, MonitoringStation,
        NotificationQueueItem, PollutionIncident, User, UserStationSubscription,
    )
    with SessionLocal() as s:
        incident_ids = select(PollutionIncident.id).where(PollutionIncident.station_id.in_(station_ids))
        s.execute(delete(NotificationQueueItem).where(NotificationQueueItem.incident_id.in_(incident_ids)))
        s.execute(delete(NotificationQueueItem).where(NotificationQueueItem.recipient_email.in_(emails)))
        s.execute(delete(ExportJob).where(ExportJob.station_id.in_(station_ids)))
        s.execute(delete(UserStationSubscription).where(UserStationSubscription.station_id.in_(station_ids)))
        s.execute(delete(User).where(User.email.in_(emails)))
        s.execute(delete(PollutionIncident).where(PollutionIncident.station_id.in_(station_ids)))
        s.execute(delete(DailyPollutionSummary).where(DailyPollutionSummary.station_id.in_(station_ids)))
        s.execute(delete(AirQualityRecord).where(AirQualityRecord.station_id.in_(station_ids)))
        s.execute(delete(MonitoringStation).where(MonitoringStation.id.in_(station_ids)))
        s.commit()


@pytest.fixture()
def factory(db_ready):
    """Creates temporary stations, subscribers and measurements."""
    from app.database import SessionLocal
    from app.models import MonitoringStation, User, UserStationSubscription
    from app.services.record_writer import save_records

    created_stations: list[int] = []
    created_emails: list[str] = []

    class Factory:
        def station(self, active: bool = False) -> int:
            with SessionLocal() as s:
                station = MonitoringStation(
                    name=f"Test {uuid.uuid4().hex[:8]}",
                    latitude=Decimal("50.00000"),
                    longitude=Decimal("30.00000"),
                    is_active=active,
                )
                s.add(station)
                s.commit()
                created_stations.append(station.id)
                return station.id

        def subscriber(self, station_id: int, email_enabled: bool = True) -> str:
            email = f"test-{uuid.uuid4().hex[:8]}@example.com"
            with SessionLocal() as s:
                user = User(name="Тест", email=email)
                s.add(user)
                s.flush()
                s.add(UserStationSubscription(
                    user_id=user.id, station_id=station_id, email_enabled=email_enabled,
                ))
                s.commit()
            created_emails.append(email)
            return email

        def measurements(self, station_id: int, start: datetime, pm2_5: list, pm10=None, **fixed):
            pm10 = pm10 or [10] * len(pm2_5)
            rows = []
            for hour, (v25, v10) in enumerate(zip(pm2_5, pm10)):
                rows.append({
                    "station_id": station_id,
                    "recorded_at": start + timedelta(hours=hour),
                    "pm2_5": None if v25 is None else Decimal(str(v25)),
                    "pm10": None if v10 is None else Decimal(str(v10)),
                    "no2": Decimal(str(fixed.get("no2", 10))),
                    "o3": Decimal(str(fixed.get("o3", 10))),
                    "co": Decimal("100"),
                    "aqi": fixed.get("aqi", 10),
                })
            return save_records(rows)

    yield Factory()
    _cleanup(created_stations, created_emails)


UTC = timezone.utc
