import logging
from datetime import timedelta

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app.services.ingestion_service import ingest
from app.services.rollup_service import (
    aggregate_daily_summaries,
    cleanup_old_records,
    find_days_without_summary,
)
from app.services.station_reader import load_active_stations
from app.timeutils import LOCAL_TZ_NAME, today_local

logger = logging.getLogger(__name__)


def run_hourly_ingestion() -> dict:
    """Погодинний збір (обов'язки Ролі 3): той самий сервіс, що й ручний запуск."""
    stations = load_active_stations()
    if not stations:
        logger.warning("Планувальник: активні станції не знайдено.")
        return {"stations": 0, "upserted": 0, "errors": {}, "incidents": None}

    result, stored = ingest(stations, save=True)

    logger.info(
        "Погодинний збір завершено: станцій=%s, збережено=%s, помилок=%s",
        len(stations),
        stored["upserted"],
        len(result.errors),
    )
    return {
        "stations": len(stations),
        "upserted": stored["upserted"],
        "errors": result.errors,
        "incidents": stored["incidents"],
    }


ROLLUP_CATCH_UP_DAYS = 3


def run_daily_rollup(catch_up_days: int = ROLLUP_CATCH_UP_DAYS) -> int:
    """Агрегувати вчорашню добу (за Києвом) і досчитати пропущені.

    - останні `catch_up_days` діб перераховуються завжди (upsert
      ідемпотентний, а дані за них могли надійти із запізненням);
    - додатково досчитуються всі старіші доби, для яких є виміри,
      але немає підсумку (планувальник не працював кілька днів).
    """
    today = today_local()
    days = {today - timedelta(days=offset) for offset in range(1, catch_up_days + 1)}
    days.update(find_days_without_summary(before=today))

    processed = 0
    for day in sorted(days):
        processed += len(aggregate_daily_summaries(target_date=day))
    logger.info(
        "Добову агрегацію завершено: діб=%s, записів станція/доба=%s",
        len(days),
        processed,
    )
    return processed


def run_daily_retention(retention_days: int = 60) -> int:
    deleted = cleanup_old_records(retention_days=retention_days)
    logger.info(
        "Очищення застарілих даних (>%s дн.) завершено: видалено рядків=%s",
        retention_days,
        deleted,
    )
    return deleted


def run_nightly_maintenance(retention_days: int = 60) -> dict:
    """Нічна задача: спочатку агрегація, потім очищення (тільки після неї)."""
    aggregated = run_daily_rollup()
    deleted = run_daily_retention(retention_days=retention_days)
    return {"aggregated": aggregated, "deleted": deleted}


def build_scheduler() -> BlockingScheduler:
    # Календарна доба системи — київська (app/timeutils.py), тож і розклад
    # задається за Києвом; APScheduler сам враховує перехід на літній час.
    scheduler = BlockingScheduler(timezone=LOCAL_TZ_NAME)

    scheduler.add_job(
        run_hourly_ingestion,
        trigger=CronTrigger(minute=5, timezone=LOCAL_TZ_NAME),
        id="hourly_air_quality_ingestion",
        name="Погодинний збір показників Open-Meteo",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.add_job(
        run_nightly_maintenance,
        trigger=CronTrigger(hour=0, minute=15, timezone=LOCAL_TZ_NAME),
        id="daily_pollution_rollup",
        name="00:15 (Київ): агрегація в daily_pollution_summaries, потім очищення > 60 днів",
        replace_existing=True,
        max_instances=1,
    )

    return scheduler
