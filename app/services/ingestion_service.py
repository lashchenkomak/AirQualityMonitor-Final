"""Єдиний сервіс збору даних для ручного й автоматичного запуску.

Однаковий ланцюжок і для `python -m scripts.fetch_air_quality --save`,
і для погодинної задачі планувальника:

1. паралельний запит Open-Meteo для активних станцій (Роль 2);
2. пакетний upsert вимірів (Роль 1 / Роль 3);
3. детекція перевищень критичних порогів, смогу й аномальних стрибків,
   створення / оновлення / закриття інцидентів (Роль 5);
4. постановка листів підписникам у чергу (Роль 6).

Без збереження (`save=False`) нічого не пишеться в БД: ні виміри,
ні інциденти, ні листи.
"""

import asyncio
import logging

from app.services.air_quality_client import AirQualityClient
from app.services.air_quality_dto import FetchResult, StationDTO
from app.services.incident_notification_hook import run_detection_and_enqueue
from app.services.record_writer import save_records

logger = logging.getLogger(__name__)

BATCH_SIZE = 500


def fetch_measurements(
    stations: list[StationDTO],
    client: AirQualityClient | None = None,
) -> FetchResult:
    client = client or AirQualityClient()
    return asyncio.run(client.fetch(stations))


def store_and_analyze(result: FetchResult) -> dict:
    """Зберегти виміри й одразу запустити аналіз інцидентів для цих станцій."""
    rows = result.to_records()
    upserted = 0
    for start in range(0, len(rows), BATCH_SIZE):
        upserted += save_records(rows[start:start + BATCH_SIZE])

    incidents = None
    station_ids = sorted({record.station_id for record in result.records})
    if station_ids:
        try:
            incidents = run_detection_and_enqueue(station_ids=station_ids)
            logger.info("Аналіз інцидентів: %s", incidents)
        except Exception:
            # Виміри вже збережені; інциденти й листи буде створено
            # під час наступного запуску (див. run_detection_and_enqueue).
            logger.exception("Помилка під час аналізу інцидентів")

    return {"upserted": upserted, "incidents": incidents}


def ingest(
    stations: list[StationDTO],
    save: bool = True,
    client: AirQualityClient | None = None,
) -> tuple[FetchResult, dict]:
    result = fetch_measurements(stations, client)
    if not save:
        return result, {"upserted": 0, "incidents": None}
    return result, store_and_analyze(result)
