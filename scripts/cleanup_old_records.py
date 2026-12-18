import argparse
import json
import logging
from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError

from app.services.rollup_service import (
    calculate_retention_cutoff,
    cleanup_old_records,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Очистка устаревших почасовых замеров из air_quality_records"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=60,
        help="Срок хранения почасовых записей в днях (по умолчанию 60)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Только посчитать количество устаревших записей без удаления",
    )
    args = parser.parse_args()

    if args.days < 1:
        parser.error("--days должен быть >= 1")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    now = datetime.now(timezone.utc)
    cutoff = calculate_retention_cutoff(retention_days=args.days, now=now)

    try:
        affected = cleanup_old_records(
            retention_days=args.days,
            now=now,
            dry_run=args.dry_run,
        )
        print(
            json.dumps(
                {
                    "mode": "dry_run" if args.dry_run else "delete",
                    "retention_days": args.days,
                    "cutoff_utc": cutoff.isoformat(),
                    "records_affected": affected,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except SQLAlchemyError as exc:
        logging.error("Ошибка БД при очистке данных: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())