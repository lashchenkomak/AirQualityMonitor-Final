"""CSV/PDF reports (Role 6): readable labels, Kyiv days, empty and long reports."""

import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

UTC = timezone.utc


def _add_incident(station_id, pollutant, measured, threshold, detected_at, resolved_at=None):
    from app.database import SessionLocal
    from app.models import PollutionIncident
    with SessionLocal() as s:
        s.add(PollutionIncident(
            station_id=station_id, pollutant=pollutant,
            measured_value=Decimal(measured), threshold_value=Decimal(threshold),
            detected_at=detected_at, resolved_at=resolved_at,
        ))
        s.commit()


def _report(station_id, date_from, date_to, fmt, tmp_path):
    from app.database import SessionLocal
    from app.services import export_service as es
    with SessionLocal() as s:
        data = es._collect_report_data(s, station_id, date_from, date_to)
        target = tmp_path / f"report.{fmt}"
        (es._build_csv if fmt == "csv" else es._build_pdf)(data, target)
        return data, target


def test_incident_period_uses_kyiv_days(factory, tmp_path):
    station = factory.station()
    # 22:30 UTC on 10.11 = 00:30 on 11.11 in Kyiv.
    _add_incident(station, "pm2_5", "70", "50", datetime(2026, 11, 10, 22, 30, tzinfo=UTC))

    data, _ = _report(station, date(2026, 11, 10), date(2026, 11, 10), "csv", tmp_path)
    assert data["incidents"] == []
    data, _ = _report(station, date(2026, 11, 11), date(2026, 11, 11), "csv", tmp_path)
    assert len(data["incidents"]) == 1


def test_csv_is_machine_readable_with_labels(factory, tmp_path):
    from app.services.rollup_service import aggregate_daily_summaries
    station = factory.station()
    factory.measurements(station, datetime(2026, 11, 9, 22, tzinfo=UTC), [5, 15, 25])
    aggregate_daily_summaries(target_date=date(2026, 11, 10))
    _add_incident(station, "smog", "2", "2", datetime(2026, 11, 10, 8, tzinfo=UTC))
    _add_incident(station, "spike_pm2_5", "3.5", "2", datetime(2026, 11, 10, 9, tzinfo=UTC),
                  datetime(2026, 11, 10, 12, tzinfo=UTC))

    _, path = _report(station, date(2026, 11, 10), date(2026, 11, 10), "csv", tmp_path)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM for Excel
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))

    header = rows[rows.index(next(r for r in rows if r and r[0] == "summary_date"))]
    assert header[:4] == ["summary_date", "min_pm2_5", "avg_pm2_5", "max_pm2_5"]
    day = rows[rows.index(header) + 1]
    assert day[0] == "2026-11-10" and day[1] == "5.00" and day[3] == "25.00"

    text = path.read_text(encoding="utf-8-sig")
    assert "Смог" in text and "Аномальний стрибок PM2.5" in text
    assert "pollutants_above_critical" in text and "ratio_to_24h_moving_average" in text
    assert "2026-11-10T10:00+02:00" in text  # 08:00 UTC shown in Kyiv time


def test_pdf_empty_and_multipage(factory, tmp_path):
    from pypdf import PdfReader
    station = factory.station()

    _, empty = _report(station, date(2026, 11, 1), date(2026, 11, 30), "pdf", tmp_path)
    reader = PdfReader(empty)
    text = reader.pages[0].extract_text()
    assert len(reader.pages) == 1
    assert "відсутні" in text and "не зафіксовано" in text

    start = datetime(2026, 11, 1, 6, tzinfo=UTC)
    for hour in range(120):
        _add_incident(station, "pm10", "120", "100", start + timedelta(hours=hour * 5),
                      start + timedelta(hours=hour * 5 + 2))
    _, long_report = _report(station, date(2026, 11, 1), date(2026, 11, 30), "pdf", tmp_path)
    reader = PdfReader(long_report)
    assert len(reader.pages) > 1
    first = reader.pages[0].extract_text()
    assert "PM10 (пил)" in first and "мкг/м³" in first
    assert "сторінка 1 з" in first
