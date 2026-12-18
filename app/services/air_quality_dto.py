from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class StationDTO:
    id: int
    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class AirQualityRecordDTO:
    station_id: int
    recorded_at: datetime
    pm2_5: Decimal | None
    pm10: Decimal | None
    no2: Decimal | None
    o3: Decimal | None
    co: Decimal | None
    aqi: int | None

    def to_record(self) -> dict:
        # Формат для существующей save_records().
        return asdict(self)

    def to_json(self) -> dict:
        # Формат для просмотра: JSON не поддерживает datetime и Decimal.
        return {
            key: value.isoformat() if isinstance(value, datetime)
            else str(value) if isinstance(value, Decimal)
            else value
            for key, value in self.to_record().items()
        }


@dataclass
class FetchResult:
    records: list[AirQualityRecordDTO] = field(default_factory=list)
    errors: dict[int, str] = field(default_factory=dict)
    empty_stations: list[int] = field(default_factory=list)

    def to_records(self) -> list[dict]:
        return [record.to_record() for record in self.records]