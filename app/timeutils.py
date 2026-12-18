"""Єдині правила роботи з часом для всього проєкту.

- У PostgreSQL усі мітки часу зберігаються в UTC (TIMESTAMPTZ).
- Календарна доба системи — доба за київським часом (Europe/Kyiv):
  за нею агрегуються добові підсумки, фільтрується вебінтерфейс і REST API,
  формуються CSV/PDF-звіти та перевіряється очищення даних.
- Переходи на літній і зимовий час враховує zoneinfo: доба може мати
  23 або 25 годин.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

LOCAL_TZ_NAME = "Europe/Kyiv"
LOCAL_TZ = ZoneInfo(LOCAL_TZ_NAME)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def today_local() -> date:
    return datetime.now(LOCAL_TZ).date()


def yesterday_local() -> date:
    return today_local() - timedelta(days=1)


def to_local(value: datetime | None) -> datetime | None:
    """UTC (або naive як UTC) -> київський час."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(LOCAL_TZ)


def local_date(value: datetime) -> date:
    """Київська календарна дата моменту часу."""
    return to_local(value).date()


def local_day_bounds_utc(start: date, end: date | None = None) -> tuple[datetime, datetime]:
    """Межі [start 00:00, end+1 00:00) за київським часом, переведені в UTC."""
    end = start if end is None else end
    begin = datetime.combine(start, time.min, tzinfo=LOCAL_TZ)
    finish = datetime.combine(end + timedelta(days=1), time.min, tzinfo=LOCAL_TZ)
    return begin.astimezone(timezone.utc), finish.astimezone(timezone.utc)


def format_local(value: datetime | None, pattern: str = "%d.%m.%Y %H:%M") -> str:
    local = to_local(value)
    return local.strftime(pattern) if local else "—"
