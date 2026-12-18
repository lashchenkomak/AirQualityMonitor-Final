"""Pydantic-схеми відповідей REST API (/api/...).

Час повертається у форматі ISO 8601 за київським часом зі зміщенням
(наприклад, 2026-12-18T14:00:00+02:00). Концентрації — у мкг/м³.
"""

from datetime import date, datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int = Field(description="Кількість записів за фільтром")
    page: int
    per_page: int
    pages: int


class StationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    latitude: float
    longitude: float
    is_active: bool


class MeasurementOut(BaseModel):
    station_id: int
    station_name: str
    recorded_at: datetime
    pm2_5: float | None
    pm10: float | None
    no2: float | None
    o3: float | None
    co: float | None
    aqi: int | None = Field(description="European AQI")


class DailySummaryOut(BaseModel):
    station_id: int
    station_name: str
    summary_date: date = Field(description="Календарна доба за київським часом")
    min_pm2_5: float | None
    avg_pm2_5: float | None
    max_pm2_5: float | None
    min_pm10: float | None
    avg_pm10: float | None
    max_pm10: float | None
    worst_aqi: int | None
    hazard_level: str = Field(description="good | moderate | unhealthy | hazardous")


class IncidentOut(BaseModel):
    id: int
    station_id: int
    station_name: str
    pollutant: str = Field(description="pm2_5 | pm10 | no2 | o3 | smog | spike_pm2_5 | spike_pm10")
    pollutant_name: str
    measured_value: float = Field(
        description="Концентрація; для smog — кількість забруднювачів вище "
        "критичного порогу; для spike_* — у скільки разів вище фону"
    )
    threshold_value: float
    detected_at: datetime
    resolved_at: datetime | None
    status: str = Field(description="active | resolved")
