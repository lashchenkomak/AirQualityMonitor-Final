"""Daily rollup on PostgreSQL: Kyiv calendar days, MIN/AVG/MAX, catch-up, retention."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

UTC = timezone.utc


def _summary(station_id, day):
    from app.database import SessionLocal
    from app.models import DailyPollutionSummary
    with SessionLocal() as s:
        return s.query(DailyPollutionSummary).filter_by(station_id=station_id, summary_date=day).one_or_none()


def test_rollup_uses_kyiv_day_and_min_avg_max(factory):
    from app.services.rollup_service import aggregate_daily_summaries
    station = factory.station()
    # 10.11.2026 in Kyiv = 09.11 22:00 UTC .. 10.11 22:00 UTC (UTC+2).
    factory.measurements(station, datetime(2026, 11, 9, 22, tzinfo=UTC), [4, 8, 12] + [6] * 21,
                         pm10=[20, 40, 60] + [30] * 21)
    # 23:00 UTC on 10.11 is already 11.11 in Kyiv: must not be counted for 10.11.
    factory.measurements(station, datetime(2026, 11, 10, 22, tzinfo=UTC), [99], pm10=[99])

    aggregate_daily_summaries(target_date=date(2026, 11, 10))
    summary = _summary(station, date(2026, 11, 10))

    assert summary.min_pm2_5 == Decimal("4.00")
    assert summary.max_pm2_5 == Decimal("12.00")
    assert summary.avg_pm2_5 == Decimal("6.25")
    assert summary.min_pm10 == Decimal("20.00")
    assert summary.max_pm10 == Decimal("60.00")


def test_missing_days_are_found_and_backfilled(factory):
    from app.services.rollup_service import aggregate_daily_summaries, find_days_without_summary
    station = factory.station()
    days = [date(2026, 11, 20) + timedelta(days=offset) for offset in range(5)]
    for day in days:
        factory.measurements(station, datetime(day.year, day.month, day.day, 8, tzinfo=UTC), [10, 20])

    missing = find_days_without_summary(before=date(2026, 12, 1))
    assert set(days) <= set(missing)

    for day in days:
        aggregate_daily_summaries(target_date=day)
    assert not set(days) & set(find_days_without_summary(before=date(2026, 12, 1)))


def test_retention_keeps_hours_of_days_without_summary(factory):
    from app.database import SessionLocal
    from app.models import DailyPollutionSummary
    from app.services.rollup_service import cleanup_old_records
    station = factory.station()
    # 22:30 UTC on 10.09.2026 is 01:30 on 11.09 in Kyiv (UTC+3).
    factory.measurements(station, datetime(2026, 9, 10, 22, 30, tzinfo=UTC), [10])
    now = datetime(2026, 12, 18, tzinfo=UTC)

    def candidates():
        return cleanup_old_records(retention_days=60, now=now, dry_run=True)

    before = candidates()
    with SessionLocal() as s:
        # A summary for the UTC date (10.09) must not unlock deletion.
        s.add(DailyPollutionSummary(station_id=station, summary_date=date(2026, 9, 10), hazard_level="good"))
        s.commit()
    assert candidates() == before
    with SessionLocal() as s:
        s.add(DailyPollutionSummary(station_id=station, summary_date=date(2026, 9, 11), hazard_level="good"))
        s.commit()
    assert candidates() == before + 1
