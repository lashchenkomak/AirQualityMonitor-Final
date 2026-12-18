"""Єдиний часовий пояс календарних діб: Europe/Kyiv (app/timeutils.py)."""

from datetime import date, datetime, timedelta, timezone

from app.timeutils import local_date, local_day_bounds_utc, to_local

UTC = timezone.utc


def test_local_date_around_midnight_winter():
    # 21:59 UTC = 23:59 Kyiv (same day), 22:00 UTC = 00:00 Kyiv (next day).
    assert local_date(datetime(2026, 12, 17, 21, 59, tzinfo=UTC)) == date(2026, 12, 17)
    assert local_date(datetime(2026, 12, 17, 22, 0, tzinfo=UTC)) == date(2026, 12, 18)


def test_local_date_around_midnight_summer():
    assert local_date(datetime(2026, 7, 1, 20, 59, tzinfo=UTC)) == date(2026, 7, 1)
    assert local_date(datetime(2026, 7, 1, 21, 0, tzinfo=UTC)) == date(2026, 7, 2)


def test_period_bounds_are_half_open_and_cover_whole_days():
    start, end = local_day_bounds_utc(date(2026, 12, 1), date(2026, 12, 3))
    assert start == datetime(2026, 11, 30, 22, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 3, 22, 0, tzinfo=UTC)
    assert end - start == timedelta(days=3)


def test_period_across_daylight_saving_change():
    # 28.03 (UTC+2) .. 29.03 (switch to UTC+3): 24 + 23 hours.
    start, end = local_day_bounds_utc(date(2026, 3, 28), date(2026, 3, 29))
    assert end - start == timedelta(hours=47)


def test_naive_datetime_is_treated_as_utc():
    assert to_local(datetime(2026, 12, 1, 10, 0)).hour == 12
