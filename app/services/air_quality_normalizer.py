from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from app.services.air_quality_dto import AirQualityRecordDTO


# Слева — имя Open-Meteo, справа — колонка нашей БД.
FIELD_MAP = {
    "pm2_5": "pm2_5",
    "pm10": "pm10",
    "nitrogen_dioxide": "no2",
    "ozone": "o3",
    "carbon_monoxide": "co",
    "european_aqi": "aqi",
}


def normalize_number(value, field: str):
    if value is None:
        return None

    if type(value) not in (int, float):
        raise ValueError(f"{field}: ожидалось число или null")

    number = Decimal(str(value))
    if not number.is_finite() or number < 0:
        raise ValueError(f"{field}: некорректное значение {value}")

    if field == "aqi":
        # В существующей PostgreSQL-схеме используется SMALLINT.
        if number != number.to_integral_value() or number > 32767:
            raise ValueError("aqi: требуется целое число от 0 до 32767")
        return int(number)

    # Существующие колонки концентраций имеют тип NUMERIC(6, 2).
    if number > Decimal("9999.99"):
        raise ValueError(f"{field}: значение не помещается в NUMERIC(6, 2)")

    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def normalize_response(
    station_id: int,
    payload: dict,
    cutoff: datetime,
) -> list[AirQualityRecordDTO]:
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("cutoff должен содержать часовой пояс")
    cutoff = cutoff.astimezone(timezone.utc)

    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError("Open-Meteo вернул ошибку или неверную структуру")

    hourly = payload.get("hourly")
    units = payload.get("hourly_units")
    if not isinstance(hourly, dict) or not isinstance(units, dict):
        raise ValueError("В ответе нет hourly или hourly_units")

    times = hourly.get("time")
    if not isinstance(times, list) or units.get("time") != "unixtime":
        raise ValueError("Ожидался массив time в формате unixtime")

    for api_field, db_field in FIELD_MAP.items():
        values = hourly.get(api_field)
        if not isinstance(values, list) or len(values) != len(times):
            raise ValueError(f"{api_field}: длина массива не совпадает с time")

        expected = "EAQI" if db_field == "aqi" else "μg/m³"
        actual = str(units.get(api_field, "")).replace("µ", "μ")
        if actual != expected:
            raise ValueError(f"{api_field}: неожиданные единицы {actual!r}")

    records = []
    previous = None

    for index, timestamp in enumerate(times):
        if type(timestamp) is not int or timestamp % 3600 != 0:
            raise ValueError("time: ожидалась целая часовая отметка Unix")
        if previous is not None and timestamp <= previous:
            raise ValueError("time: часы повторяются или идут не по порядку")
        previous = timestamp

        try:
            recorded_at = datetime.fromtimestamp(timestamp, timezone.utc)
        except (ValueError, OverflowError, OSError) as exc:
            raise ValueError("time: недопустимая дата") from exc

        # API также возвращает прогноз. Будущие часы не сохраняем.
        if recorded_at > cutoff:
            continue

        values = {
            db_field: normalize_number(hourly[api_field][index], db_field)
            for api_field, db_field in FIELD_MAP.items()
        }

        # Полностью пустой час не должен создавать запись в БД.
        if all(value is None for value in values.values()):
            continue

        records.append(AirQualityRecordDTO(
            station_id=station_id,
            recorded_at=recorded_at,
            **values,
        ))

    return records