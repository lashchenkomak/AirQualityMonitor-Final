from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.services.rollup_service import (
    calculate_retention_cutoff,
    determine_hazard_level,
    get_day_bounds,
)
from app.services.scheduler_service import build_scheduler

THRESHOLDS = {
    "pm2_5": (Decimal("25.00"), Decimal("50.00")),
    "pm10": (Decimal("50.00"), Decimal("100.00")),
    "no2": (Decimal("100.00"), Decimal("200.00")),
    "o3": (Decimal("100.00"), Decimal("180.00")),
}


def test_hazard_level_good():
    level = determine_hazard_level(
        peak_values={
            "pm2_5": Decimal("12.00"),
            "pm10": Decimal("20.00"),
            "no2": Decimal("30.00"),
            "o3": Decimal("40.00"),
        },
        worst_aqi=15,
        thresholds=THRESHOLDS,
    )
    assert level == "good"


def test_hazard_level_moderate_by_warning_threshold():
    level = determine_hazard_level(
        peak_values={
            "pm2_5": Decimal("26.50"),
            "pm10": Decimal("30.00"),
            "no2": None,
            "o3": None,
        },
        worst_aqi=18,
        thresholds=THRESHOLDS,
    )
    assert level == "moderate"


def test_hazard_level_unhealthy_by_critical_threshold():
    level = determine_hazard_level(
        peak_values={
            "pm2_5": Decimal("55.00"),
            "pm10": Decimal("40.00"),
            "no2": None,
            "o3": None,
        },
        worst_aqi=45,
        thresholds=THRESHOLDS,
    )
    assert level == "unhealthy"


def test_hazard_level_hazardous_by_extreme_concentration_or_aqi():
    level_by_conc = determine_hazard_level(
        peak_values={"pm2_5": Decimal("80.00")},
        worst_aqi=50,
        thresholds=THRESHOLDS,
    )
    assert level_by_conc == "hazardous"

    level_by_aqi = determine_hazard_level(
        peak_values={"pm2_5": Decimal("10.00")},
        worst_aqi=105,
        thresholds=THRESHOLDS,
    )
    assert level_by_aqi == "hazardous"


def test_day_bounds_are_kyiv_calendar_days():
    # Winter time: Kyiv = UTC+2, the day starts at 22:00 UTC the day before.
    start_dt, end_dt = get_day_bounds(date(2026, 12, 2))
    assert start_dt == datetime(2026, 12, 1, 22, 0, tzinfo=timezone.utc)
    assert end_dt == datetime(2026, 12, 2, 22, 0, tzinfo=timezone.utc)


def test_day_bounds_summer_time():
    # Summer time: Kyiv = UTC+3.
    start_dt, end_dt = get_day_bounds(date(2026, 7, 15))
    assert start_dt == datetime(2026, 7, 14, 21, 0, tzinfo=timezone.utc)
    assert end_dt == datetime(2026, 7, 15, 21, 0, tzinfo=timezone.utc)


def test_day_bounds_daylight_saving_transitions():
    # 29.03.2026 clocks go forward: the day has 23 hours.
    start_dt, end_dt = get_day_bounds(date(2026, 3, 29))
    assert end_dt - start_dt == timedelta(hours=23)
    # 25.10.2026 clocks go back: the day has 25 hours.
    start_dt, end_dt = get_day_bounds(date(2026, 10, 25))
    assert end_dt - start_dt == timedelta(hours=25)


def test_retention_cutoff_and_validation():
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    cutoff = calculate_retention_cutoff(retention_days=60, now=now)
    assert cutoff == datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError):
        calculate_retention_cutoff(retention_days=0, now=now)

    with pytest.raises(ValueError):
        calculate_retention_cutoff(retention_days=60, now=now.replace(tzinfo=None))


def test_scheduler_registers_jobs_in_kyiv_time():
    scheduler = build_scheduler()
    jobs = {job.id: job for job in scheduler.get_jobs()}
    # Hourly ingestion + nightly job (rollup first, then retention cleanup).
    assert set(jobs) == {
        "hourly_air_quality_ingestion",
        "daily_pollution_rollup",
    }
    nightly = jobs["daily_pollution_rollup"].trigger
    assert str(nightly.timezone) == "Europe/Kyiv"
    fields = {field.name: str(field) for field in nightly.fields}
    assert fields["hour"] == "0" and fields["minute"] == "15"


@pytest.mark.parametrize("aqi, expected", [
    (40, "good"),
    (41, "moderate"),
    (60, "moderate"),
    (61, "unhealthy"),
    (100, "unhealthy"),
    (101, "hazardous"),
])
def test_hazard_level_follows_european_aqi_bands(aqi, expected):
    assert determine_hazard_level(peak_values={}, worst_aqi=aqi, thresholds=THRESHOLDS) == expected
