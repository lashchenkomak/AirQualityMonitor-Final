"""REST API /api/* (Role 7 controllers) on real PostgreSQL data."""

from datetime import date, datetime, timezone

import pytest

UTC = timezone.utc


@pytest.fixture()
def client(db_ready):
    from fastapi.testclient import TestClient
    from app.web.main import app
    return TestClient(app)


@pytest.fixture()
def dataset(factory):
    from app.services.incident_service import detect_incidents
    from app.services.rollup_service import aggregate_daily_summaries
    station = factory.station()
    # 10.11 in Kyiv: 24 hours, a critical PM2.5 episode at the end.
    factory.measurements(station, datetime(2026, 11, 9, 22, tzinfo=UTC), [10] * 20 + [70] * 4)
    aggregate_daily_summaries(target_date=date(2026, 11, 10))
    detect_incidents(station_ids=[station])
    return station


def test_docs_and_openapi(client):
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/stations", "/api/stations/{station_id}", "/api/measurements",
                 "/api/measurements/latest", "/api/daily-summaries", "/api/incidents"):
        assert path in paths


def test_stations(client, dataset):
    stations = client.get("/api/stations").json()
    assert any(s["id"] == dataset for s in stations)
    one = client.get(f"/api/stations/{dataset}").json()
    assert one["id"] == dataset and isinstance(one["latitude"], float)

    missing = client.get("/api/stations/987654321")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/json")


def test_measurements_filter_and_pagination(client, dataset):
    url = f"/api/measurements?station_id={dataset}&date_from=2026-11-10&date_to=2026-11-10"
    page = client.get(url + "&per_page=10&page=2").json()
    assert page["total"] == 24 and page["pages"] == 3 and len(page["items"]) == 10
    item = page["items"][0]
    assert item["recorded_at"].endswith("+02:00")  # Kyiv time

    # The previous Kyiv day has none of these hours.
    other = client.get(f"/api/measurements?station_id={dataset}&date_from=2026-11-09&date_to=2026-11-09").json()
    assert other["total"] == 0


def test_latest_measurement(client, dataset):
    latest = client.get(f"/api/measurements/latest?station_id={dataset}").json()
    assert len(latest) == 1
    assert latest[0]["recorded_at"].startswith("2026-11-10T23:00")
    assert latest[0]["pm2_5"] == 70.0


def test_daily_summaries(client, dataset):
    page = client.get(f"/api/daily-summaries?station_id={dataset}&date_from=2026-11-10").json()
    assert page["total"] == 1
    summary = page["items"][0]
    assert summary["summary_date"] == "2026-11-10"
    assert summary["min_pm2_5"] == 10.0 and summary["max_pm2_5"] == 70.0


def test_incidents_filters(client, dataset):
    base = f"/api/incidents?station_id={dataset}"
    everything = client.get(base).json()
    assert {i["pollutant"] for i in everything["items"]} >= {"pm2_5", "spike_pm2_5"}

    only = client.get(base + "&pollutant=pm2_5&status=active").json()
    assert only["total"] == 1
    incident = only["items"][0]
    assert incident["status"] == "active" and incident["pollutant_name"].startswith("PM2.5")

    assert client.get(base + "&status=resolved&pollutant=pm2_5").json()["total"] == 0


@pytest.mark.parametrize("query", [
    "/api/measurements?date_from=2026-12-10&date_to=2026-12-01",
    "/api/measurements?per_page=0",
    "/api/measurements?per_page=100000",
    "/api/measurements?page=0",
    "/api/measurements?date_from=10.12.2026",
    "/api/incidents?status=open",
    "/api/incidents?pollutant=xyz",
    "/api/daily-summaries?station_id=abc",
])
def test_validation_errors(client, query):
    response = client.get(query)
    assert response.status_code == 422
    assert "detail" in response.json()


def test_unknown_station_filter_is_404(client):
    assert client.get("/api/incidents?station_id=987654321").status_code == 404
