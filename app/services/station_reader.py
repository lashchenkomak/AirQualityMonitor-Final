from sqlalchemy import select

from app.database import SessionLocal
from app.models.station import MonitoringStation
from app.services.air_quality_dto import StationDTO


def load_active_stations(station_id: int | None = None) -> list[StationDTO]:
    query = select(MonitoringStation).where(
        MonitoringStation.is_active.is_(True)
    ).order_by(MonitoringStation.id)

    if station_id is not None:
        query = query.where(MonitoringStation.id == station_id)

    with SessionLocal() as session:
        return [
            StationDTO(
                id=station.id,
                name=station.name,
                latitude=float(station.latitude),
                longitude=float(station.longitude),
            )
            for station in session.scalars(query)
        ]