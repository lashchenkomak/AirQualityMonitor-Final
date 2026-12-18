import argparse
import logging

from app.services.scheduler_service import (
    build_scheduler,
    run_hourly_ingestion,
    run_nightly_maintenance,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Планировщик фоновых задач AirQualityMonitor"
    )
    parser.add_argument(
        "--run-now",
        action="store_true",
        help="Выполнить один цикл всех задач сразу перед запуском расписания",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.run_now:
        logging.info("Запуск немедленного цикла задач (--run-now)...")
        run_hourly_ingestion()
        run_nightly_maintenance()

    scheduler = build_scheduler()
    for job in scheduler.get_jobs():
        logging.info("Зарегистрирована задача '%s': %s", job.id, job.trigger)

    logging.info("Планировщик запущен (Ctrl+C для остановки)...")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logging.info("Планировщик остановлен.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())