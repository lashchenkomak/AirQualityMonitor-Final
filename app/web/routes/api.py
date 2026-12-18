"""REST API для аналітичних даних (документація Swagger: /docs).

Тільки читання з наявних таблиць PostgreSQL. Фільтри дат — календарні
доби за київським часом, як у вебінтерфейсі та звітах.
"""

import math
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.labels import pollutant_name
from app.models.air_quality import AirQualityRecord
from app.models.daily_summary import DailyPollutionSummary
from app.models.incident import PollutionIncident
from app.models.station import MonitoringStation
from app.timeutils import local_day_bounds_utc, to_local
from app.web.deps import get_db
from app.web.schemas import DailySummaryOut, IncidentOut, MeasurementOut, Page, StationOut

router = APIRouter(prefix="/api", tags=["API"])

MAX_PER_PAGE = 500
INCIDENT_TYPES = ("pm2_5", "pm10", "no2", "o3", "smog", "spike_pm2_5", "spike_pm10")


class Pagination:
    def __init__(
        self,
        page: int = Query(1, ge=1, description="Номер сторінки, від 1"),
        per_page: int = Query(50, ge=1, le=MAX_PER_PAGE, description="Записів на сторінці"),
    ):
        self.page = page
        self.per_page = per_page

    def apply(self, query):
        return query.offset((self.page - 1) * self.per_page).limit(self.per_page)

    def wrap(self, items: list, total: int) -> dict:
        return {
            "items": items,
            "total": total,
            "page": self.page,
            "per_page": self.per_page,
            "pages": max(math.ceil(total / self.per_page), 1),
        }


def _float(value):
    return None if value is None else float(value)


def _check_period(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from не може бути пізнішою за date_to")


def _check_station(db: Session, station_id: int | None) -> None:
    if station_id is not None and db.get(MonitoringStation, station_id) is None:
        raise HTTPException(status_code=404, detail="Станцію не знайдено")


def _time_conditions(column, date_from: date | None, date_to: date | None) -> list:
    conditions = []
    if date_from:
        conditions.append(column >= local_day_bounds_utc(date_from)[0])
    if date_to:
        conditions.append(column < local_day_bounds_utc(date_to)[1])
    return conditions


def _count(db: Session, model, conditions: list) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


StationFilter = Query(None, ge=1, description="ID станції")
DateFrom = Query(None, description="Початкова дата YYYY-MM-DD (включно, за Києвом)")
DateTo = Query(None, description="Кінцева дата YYYY-MM-DD (включно, за Києвом)")


@router.get("/stations", response_model=list[StationOut], summary="Список станцій моніторингу")
def api_stations(
    active: bool | None = Query(None, description="true — лише активні, false — лише вимкнені"),
    db: Session = Depends(get_db),
):
    query = select(MonitoringStation).order_by(MonitoringStation.name)
    if active is not None:
        query = query.where(MonitoringStation.is_active.is_(active))
    return list(db.scalars(query))


@router.get("/stations/{station_id}", response_model=StationOut, summary="Інформація про станцію")
def api_station(station_id: int, db: Session = Depends(get_db)):
    station = db.get(MonitoringStation, station_id)
    if station is None:
        raise HTTPException(status_code=404, detail="Станцію не знайдено")
    return station


def _measurement(record: AirQualityRecord, station_name: str) -> dict:
    return {
        "station_id": record.station_id,
        "station_name": station_name,
        "recorded_at": to_local(record.recorded_at),
        "pm2_5": _float(record.pm2_5),
        "pm10": _float(record.pm10),
        "no2": _float(record.no2),
        "o3": _float(record.o3),
        "co": _float(record.co),
        "aqi": record.aqi,
    }


@router.get("/measurements", response_model=Page[MeasurementOut], summary="Погодинні виміри")
def api_measurements(
    station_id: int | None = StationFilter,
    date_from: date | None = DateFrom,
    date_to: date | None = DateTo,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
):
    _check_period(date_from, date_to)
    _check_station(db, station_id)
    conditions = _time_conditions(AirQualityRecord.recorded_at, date_from, date_to)
    if station_id is not None:
        conditions.append(AirQualityRecord.station_id == station_id)

    rows = db.execute(
        pagination.apply(
            select(AirQualityRecord, MonitoringStation.name)
            .join(MonitoringStation, MonitoringStation.id == AirQualityRecord.station_id)
            .where(*conditions)
            .order_by(AirQualityRecord.recorded_at.desc(), AirQualityRecord.station_id)
        )
    ).all()
    items = [_measurement(record, name) for record, name in rows]
    return pagination.wrap(items, _count(db, AirQualityRecord, conditions))


@router.get(
    "/measurements/latest",
    response_model=list[MeasurementOut],
    summary="Останній вимір кожної станції",
)
def api_latest_measurements(
    station_id: int | None = StationFilter,
    db: Session = Depends(get_db),
):
    _check_station(db, station_id)
    latest = (
        select(
            AirQualityRecord.station_id,
            func.max(AirQualityRecord.recorded_at).label("recorded_at"),
        )
        .group_by(AirQualityRecord.station_id)
    )
    if station_id is not None:
        latest = latest.where(AirQualityRecord.station_id == station_id)
    latest = latest.subquery()

    rows = db.execute(
        select(AirQualityRecord, MonitoringStation.name)
        .join(
            latest,
            (latest.c.station_id == AirQualityRecord.station_id)
            & (latest.c.recorded_at == AirQualityRecord.recorded_at),
        )
        .join(MonitoringStation, MonitoringStation.id == AirQualityRecord.station_id)
        .order_by(MonitoringStation.name)
    ).all()
    return [_measurement(record, name) for record, name in rows]


@router.get("/daily-summaries", response_model=Page[DailySummaryOut], summary="Добові підсумки")
def api_daily_summaries(
    station_id: int | None = StationFilter,
    date_from: date | None = DateFrom,
    date_to: date | None = DateTo,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
):
    _check_period(date_from, date_to)
    _check_station(db, station_id)
    conditions = []
    if station_id is not None:
        conditions.append(DailyPollutionSummary.station_id == station_id)
    if date_from:
        conditions.append(DailyPollutionSummary.summary_date >= date_from)
    if date_to:
        conditions.append(DailyPollutionSummary.summary_date <= date_to)

    rows = db.execute(
        pagination.apply(
            select(DailyPollutionSummary, MonitoringStation.name)
            .join(MonitoringStation, MonitoringStation.id == DailyPollutionSummary.station_id)
            .where(*conditions)
            .order_by(DailyPollutionSummary.summary_date.desc(), MonitoringStation.name)
        )
    ).all()
    items = [
        {
            "station_id": s.station_id,
            "station_name": name,
            "summary_date": s.summary_date,
            "min_pm2_5": _float(s.min_pm2_5),
            "avg_pm2_5": _float(s.avg_pm2_5),
            "max_pm2_5": _float(s.max_pm2_5),
            "min_pm10": _float(s.min_pm10),
            "avg_pm10": _float(s.avg_pm10),
            "max_pm10": _float(s.max_pm10),
            "worst_aqi": s.worst_aqi,
            "hazard_level": s.hazard_level,
        }
        for s, name in rows
    ]
    return pagination.wrap(items, _count(db, DailyPollutionSummary, conditions))


@router.get("/incidents", response_model=Page[IncidentOut], summary="Журнал інцидентів")
def api_incidents(
    station_id: int | None = StationFilter,
    status: Literal["all", "active", "resolved"] = Query("all", description="Статус інциденту"),
    pollutant: Literal[INCIDENT_TYPES] | None = Query(None, description="Тип інциденту"),
    date_from: date | None = DateFrom,
    date_to: date | None = DateTo,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
):
    _check_period(date_from, date_to)
    _check_station(db, station_id)
    conditions = _time_conditions(PollutionIncident.detected_at, date_from, date_to)
    if station_id is not None:
        conditions.append(PollutionIncident.station_id == station_id)
    if status == "active":
        conditions.append(PollutionIncident.resolved_at.is_(None))
    elif status == "resolved":
        conditions.append(PollutionIncident.resolved_at.is_not(None))
    if pollutant:
        conditions.append(PollutionIncident.pollutant == pollutant)

    rows = db.execute(
        pagination.apply(
            select(PollutionIncident, MonitoringStation.name)
            .join(MonitoringStation, MonitoringStation.id == PollutionIncident.station_id)
            .where(*conditions)
            .order_by(PollutionIncident.detected_at.desc(), PollutionIncident.id.desc())
        )
    ).all()
    items = [
        {
            "id": i.id,
            "station_id": i.station_id,
            "station_name": name,
            "pollutant": i.pollutant,
            "pollutant_name": pollutant_name(i.pollutant),
            "measured_value": float(i.measured_value),
            "threshold_value": float(i.threshold_value),
            "detected_at": to_local(i.detected_at),
            "resolved_at": to_local(i.resolved_at),
            "status": "active" if i.resolved_at is None else "resolved",
        }
        for i, name in rows
    ]
    return pagination.wrap(items, _count(db, PollutionIncident, conditions))
