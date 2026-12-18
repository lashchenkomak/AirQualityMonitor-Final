"""Manual (scripts.fetch_air_quality) and scheduled ingestion share one service."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.services.air_quality_dto import AirQualityRecordDTO, FetchResult, StationDTO

UTC = timezone.utc
START = datetime(2026, 11, 5, tzinfo=UTC)


class FakeClient:
    def __init__(self, station_id: int, pm2_5: list):
        self.result = FetchResult(records=[
            AirQualityRecordDTO(
                station_id=station_id,
                recorded_at=START + timedelta(hours=hour),
                pm2_5=Decimal(str(value)), pm10=Decimal("10"), no2=Decimal("10"),
                o3=Decimal("10"), co=Decimal("100"), aqi=10,
            )
            for hour, value in enumerate(pm2_5)
        ])

    async def fetch(self, stations, now=None):
        return self.result


def _counts(station_id):
    from app.database import SessionLocal
    from app.models import AirQualityRecord, NotificationQueueItem, PollutionIncident
    with SessionLocal() as s:
        records = s.query(AirQualityRecord).filter_by(station_id=station_id).count()
        incidents = s.query(PollutionIncident).filter_by(station_id=station_id).count()
        letters = (
            s.query(NotificationQueueItem)
            .join(PollutionIncident, PollutionIncident.id == NotificationQueueItem.incident_id)
            .filter(PollutionIncident.station_id == station_id)
            .count()
        )
    return records, incidents, letters


def test_preview_without_save_writes_nothing(factory):
    from app.services.ingestion_service import ingest
    station = factory.station(active=True)
    factory.subscriber(station)
    client = FakeClient(station, [10] * 24 + [70] * 4)

    result, stored = ingest([StationDTO(station, "Test", 50.0, 30.0)], save=False, client=client)

    assert len(result.records) == 28
    assert stored == {"upserted": 0, "incidents": None}
    assert _counts(station) == (0, 0, 0)


def test_save_runs_detection_and_queues_letters(factory):
    from app.services.ingestion_service import ingest
    station = factory.station(active=True)
    factory.subscriber(station)
    client = FakeClient(station, [10] * 24 + [70] * 4)

    _, stored = ingest([StationDTO(station, "Test", 50.0, 30.0)], save=True, client=client)
    _, again = ingest([StationDTO(station, "Test", 50.0, 30.0)], save=True, client=client)

    assert stored["upserted"] == 28
    assert stored["incidents"]["incident_stats"]["created"] >= 1
    # Re-sending the same hours updates rows instead of duplicating them.
    assert again["incidents"]["incident_stats"]["created"] == 0
    records, incidents, letters = _counts(station)
    assert records == 28 and incidents >= 1 and letters == 1
