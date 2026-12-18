import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from app.services.air_quality_client import AirQualityClient
from app.services.air_quality_dto import StationDTO
from app.services.air_quality_normalizer import FIELD_MAP, normalize_response


NOW = datetime(2026, 12, 3, 10, 30, tzinfo=timezone.utc)
HOUR = int(NOW.replace(minute=0).timestamp())
STATIONS = [
    StationDTO(1, "Kyiv", 50.4501, 30.5234),
    StationDTO(2, "Kharkiv", 49.9935, 36.2304),
]


def payload():
    return {
        "hourly_units": {
            "time": "unixtime",
            **{
                key: "EAQI" if key == "european_aqi" else "μg/m³"
                for key in FIELD_MAP
            },
        },
        "hourly": {
            "time": [HOUR - 3600, HOUR, HOUR + 3600],
            "pm2_5": [0, 15.125, 99],
            "pm10": [20, 25, 99],
            "nitrogen_dioxide": [None, 12, 99],
            "ozone": [30, 35, 99],
            "carbon_monoxide": [150, 160, 999],
            "european_aqi": [40, 45, 99],
        },
    }


def fetch(handler, stations=None, **options):
    client = AirQualityClient(
        transport=httpx.MockTransport(handler), retry_delay=0, **options,
    )
    return asyncio.run(client.fetch(STATIONS if stations is None else stations, now=NOW))


def test_mapping_utc_null_zero_rounding_and_future():
    records = normalize_response(7, payload(), NOW)
    assert len(records) == 2
    assert records[0].station_id == 7
    assert records[0].pm2_5 == Decimal("0.00")
    assert records[0].no2 is None
    assert records[1].pm2_5 == Decimal("15.13")
    assert records[1].o3 == Decimal("35.00")
    assert records[1].co == Decimal("160.00")
    assert records[1].aqi == 45
    assert records[1].recorded_at == NOW.replace(minute=0)
    assert set(records[1].to_record()) == {
        "station_id", "recorded_at", "pm2_5", "pm10", "no2", "o3", "co", "aqi",
    }
    assert records[1].to_json()["recorded_at"].endswith("+00:00")


@pytest.mark.parametrize("value", [True, "15", -1, float("nan"), float("inf"), 10000])
def test_invalid_concentrations_are_rejected(value):
    data = payload()
    data["hourly"]["pm2_5"][0] = value
    with pytest.raises(ValueError):
        normalize_response(1, data, NOW)


@pytest.mark.parametrize("value", [1.5, 32768])
def test_aqi_matches_database_range(value):
    data = payload()
    data["hourly"]["european_aqi"][0] = value
    with pytest.raises(ValueError):
        normalize_response(1, data, NOW)


def test_mismatched_arrays_are_rejected():
    data = payload()
    data["hourly"]["pm10"].pop()
    with pytest.raises(ValueError, match="длина"):
        normalize_response(1, data, NOW)


def test_missing_indicator_is_not_replaced_with_zero():
    data = payload()
    del data["hourly"]["ozone"]
    with pytest.raises(ValueError):
        normalize_response(1, data, NOW)


def test_wrong_units_are_rejected():
    data = payload()
    data["hourly_units"]["carbon_monoxide"] = "mg/m³"
    with pytest.raises(ValueError, match="единицы"):
        normalize_response(1, data, NOW)


def test_duplicate_hours_are_rejected():
    data = payload()
    data["hourly"]["time"][1] = data["hourly"]["time"][0]
    with pytest.raises(ValueError, match="повторяются"):
        normalize_response(1, data, NOW)


def test_naive_datetime_is_rejected():
    with pytest.raises(ValueError, match="часовой пояс"):
        normalize_response(1, payload(), NOW.replace(tzinfo=None))


def test_all_null_hours_are_skipped():
    data = payload()
    for key in FIELD_MAP:
        data["hourly"][key] = [None, None, None]
    assert normalize_response(1, data, NOW) == []


def test_request_parameters_and_all_stations():
    calls = []

    def handler(request):
        calls.append(request)
        assert request.url.params["timezone"] == "GMT"
        assert request.url.params["timeformat"] == "unixtime"
        assert request.url.params["past_days"] == "1"
        assert set(request.url.params["hourly"].split(",")) == set(FIELD_MAP)
        return httpx.Response(200, json=payload())

    result = fetch(handler)
    assert len(calls) == 2
    assert len(result.to_records()) == 4
    assert {row.station_id for row in result.records} == {1, 2}
    assert result.errors == {}


def test_failed_station_does_not_discard_successful_station():
    def handler(request):
        if request.url.params["latitude"] == "49.9935":
            return httpx.Response(503)
        return httpx.Response(200, json=payload())

    result = fetch(handler, attempts=1)
    assert len(result.records) == 2
    assert set(result.errors) == {2}


def test_temporary_server_error_is_retried():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(503) if calls < 3 else httpx.Response(200, json=payload())

    result = fetch(handler, stations=STATIONS[:1])
    assert calls == 3
    assert result.errors == {}


@pytest.mark.parametrize("status", [400, 429])
def test_client_error_is_not_retried(status):
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(status)

    result = fetch(handler, stations=STATIONS[:1])
    assert calls == 1
    assert set(result.errors) == {1}


def test_network_timeout_is_reported_after_retries():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("Read timed out", request=request)

    result = fetch(handler, stations=STATIONS[:1])
    assert calls == 3
    assert set(result.errors) == {1}


def test_invalid_json_is_reported():
    result = fetch(lambda request: httpx.Response(200, text="not json"))
    assert set(result.errors) == {1, 2}
    assert result.records == []


def test_empty_station_is_reported():
    data = payload()
    for key in data["hourly"]:
        data["hourly"][key] = []
    result = fetch(lambda request: httpx.Response(200, json=data))
    assert result.empty_stations == [1, 2]


def test_requests_are_concurrent_but_bounded():
    active = 0
    maximum = 0

    async def handler(request):
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(0)
        active -= 1
        return httpx.Response(200, json=payload())

    stations = [StationDTO(i, f"City {i}", 50, 30) for i in range(1, 7)]
    result = fetch(handler, stations=stations, concurrency=2)
    assert maximum == 2
    assert len(result.records) == 12


def test_empty_station_list_makes_no_http_requests():
    def handler(request):
        pytest.fail("Запрос не должен выполняться")

    assert fetch(handler, stations=[]).records == []