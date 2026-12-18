import csv
from datetime import date, datetime, timezone
from pathlib import Path

from mako.lookup import TemplateLookup
from sqlalchemy import select
from sqlalchemy.orm import Session
from xhtml2pdf import pisa  # или weasyprint, если установлен в системе

from app.database import SessionLocal
from app.labels import UNIT, fmt_value, hazard_name, incident_values, pollutant_name
from app.models.daily_summary import DailyPollutionSummary
from app.models.export_job import ExportJob
from app.models.incident import PollutionIncident
from app.models.station import MonitoringStation
from app.timeutils import LOCAL_TZ_NAME, format_local, local_day_bounds_utc, now_utc, to_local

BASE_DIR = Path(__file__).resolve().parent.parent.parent
TEMPLATES_DIR = BASE_DIR / "app" / "templates"
FONTS_DIR = TEMPLATES_DIR / "fonts"
DEJAVU_FONT_PATH = FONTS_DIR / "DejaVuSans.ttf"
DEJAVU_BOLD_FONT_PATH = FONTS_DIR / "DejaVuSans-Bold.ttf"
EXPORTS_DIR = BASE_DIR / "exports"
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

lookup = TemplateLookup(directories=[str(TEMPLATES_DIR)], input_encoding="utf-8")

def enqueue_export(
    session: Session,
    station_id: int,
    date_from: date,
    date_to: date,
    report_format: str = "csv",
    user_id: int | None = None,
) -> ExportJob:
    fmt = report_format.lower().strip()
    if fmt not in {"csv", "pdf"}:
        raise ValueError("Unsupported report format. Expected 'csv' or 'pdf'.")
    if date_from > date_to:
        raise ValueError("date_from must be <= date_to")

    job = ExportJob(
        user_id=user_id,
        station_id=station_id,
        report_format=fmt,
        date_from=date_from,
        date_to=date_to,
        status="pending",
    )
    session.add(job)
    session.flush()
    return job


def _collect_report_data(session: Session, station_id: int, date_from: date, date_to: date) -> dict:
    station = session.get(MonitoringStation, station_id)
    if station is None:
        raise ValueError(f"Station {station_id} not found")

    summaries = session.scalars(
        select(DailyPollutionSummary)
        .where(
            DailyPollutionSummary.station_id == station_id,
            DailyPollutionSummary.summary_date >= date_from,
            DailyPollutionSummary.summary_date <= date_to,
        )
        .order_by(DailyPollutionSummary.summary_date)
    ).all()

    # Calendar days are Kyiv days (app/timeutils.py), the same as in the
    # web journal and in the daily rollup.
    start_dt, end_dt = local_day_bounds_utc(date_from, date_to)

    incidents = session.scalars(
        select(PollutionIncident)
        .where(
            PollutionIncident.station_id == station_id,
            PollutionIncident.detected_at >= start_dt,
            PollutionIncident.detected_at < end_dt,
        )
        .order_by(PollutionIncident.detected_at, PollutionIncident.id)
    ).all()

    return {
        "station": station,
        "date_from": date_from,
        "date_to": date_to,
        "summaries": summaries,
        "incidents": incidents,
        "generated_at": now_utc(),
    }


def _iso_local(value: datetime | None) -> str:
    local = to_local(value)
    return local.isoformat(timespec="minutes") if local else ""


def _build_csv(data: dict, target_path: Path) -> None:
    """CSV for Excel and scripts: ';' separator, UTF-8 with BOM, one header
    row per table, technical codes plus readable labels, ISO-8601 times in
    Kyiv time with the UTC offset."""
    with target_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["station", data["station"].name])
        writer.writerow(["period_from", data["date_from"].isoformat()])
        writer.writerow(["period_to", data["date_to"].isoformat()])
        writer.writerow(["timezone", LOCAL_TZ_NAME])
        writer.writerow(["unit", UNIT])
        writer.writerow([])
        writer.writerow([
            "summary_date",
            "min_pm2_5", "avg_pm2_5", "max_pm2_5",
            "min_pm10", "avg_pm10", "max_pm10",
            "worst_aqi", "hazard_level", "hazard_level_uk",
        ])
        for row in data["summaries"]:
            writer.writerow([
                row.summary_date.isoformat(),
                row.min_pm2_5, row.avg_pm2_5, row.max_pm2_5,
                row.min_pm10, row.avg_pm10, row.max_pm10,
                row.worst_aqi,
                row.hazard_level,
                hazard_name(row.hazard_level),
            ])

        writer.writerow([])
        writer.writerow([
            "pollutant", "pollutant_uk", "measured_value", "threshold_value",
            "value_meaning", "detected_at", "resolved_at", "status",
        ])
        for inc in data["incidents"]:
            if inc.pollutant == "smog":
                meaning = "pollutants_above_critical"
            elif inc.pollutant.startswith("spike_"):
                meaning = "ratio_to_24h_moving_average"
            else:
                meaning = UNIT
            writer.writerow([
                inc.pollutant,
                pollutant_name(inc.pollutant),
                inc.measured_value,
                inc.threshold_value,
                meaning,
                _iso_local(inc.detected_at),
                _iso_local(inc.resolved_at),
                "resolved" if inc.resolved_at else "active",
            ])


def _pdf_context(data: dict) -> dict:
    summaries = [
        {
            "date": row.summary_date.strftime("%d.%m.%Y"),
            "min_pm2_5": fmt_value(row.min_pm2_5),
            "avg_pm2_5": fmt_value(row.avg_pm2_5),
            "max_pm2_5": fmt_value(row.max_pm2_5),
            "min_pm10": fmt_value(row.min_pm10),
            "avg_pm10": fmt_value(row.avg_pm10),
            "max_pm10": fmt_value(row.max_pm10),
            "worst_aqi": "—" if row.worst_aqi is None else row.worst_aqi,
            "hazard": hazard_name(row.hazard_level),
        }
        for row in data["summaries"]
    ]
    incidents = []
    for inc in data["incidents"]:
        value, threshold = incident_values(inc.pollutant, inc.measured_value, inc.threshold_value)
        incidents.append({
            "name": pollutant_name(inc.pollutant),
            "value": value,
            "threshold": threshold,
            "detected_at": format_local(inc.detected_at),
            "resolved_at": format_local(inc.resolved_at) if inc.resolved_at else "триває",
        })
    return {
        "station": data["station"],
        "period": f"{data['date_from']:%d.%m.%Y} — {data['date_to']:%d.%m.%Y}",
        "generated_at": format_local(data["generated_at"]),
        "unit": UNIT,
        "summaries": summaries,
        "incidents": incidents,
    }


def _build_pdf(data: dict, target_path: Path) -> None:
    template = lookup.get_template("city_report.html.mako")
    html = template.render(
        **_pdf_context(data),
        font_path=DEJAVU_FONT_PATH.resolve().as_uri(),
        font_bold_path=DEJAVU_BOLD_FONT_PATH.resolve().as_uri(),
    )
    with target_path.open("wb") as pdf_file:
        result = pisa.CreatePDF(html, dest=pdf_file, encoding="utf-8")
        if result.err:
            raise RuntimeError(f"PDF generation failed with code {result.err}")

def process_next_export_job(session: Session) -> bool:
    job = session.scalar(
        select(ExportJob)
        .where(
            ExportJob.status == "pending",
            ExportJob.attempts < ExportJob.max_iter,
        )
        .order_by(ExportJob.created_at, ExportJob.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if job is None:
        return False

    job.status = "processing"
    session.flush()

    try:
        data = _collect_report_data(session, job.station_id, job.date_from, job.date_to)
        filename = f"report_job{job.id}_station{job.station_id}_{job.date_from}_{job.date_to}.{job.report_format}"
        target_path = EXPORTS_DIR / filename

        if job.report_format == "csv":
            _build_csv(data, target_path)
        else:
            _build_pdf(data, target_path)

        job.status = "completed"
        job.file_path = str(target_path.relative_to(BASE_DIR))
        job.completed_at = datetime.now(timezone.utc)
        job.error_message = None
    except Exception as exc:
        job.attempts += 1
        job.error_message = str(exc)[:2000]
        job.status = "failed" if job.attempts >= job.max_iter else "pending"

    session.flush()
    return True


def run_export_tick() -> bool:
    with SessionLocal() as session:
        processed = process_next_export_job(session)
        session.commit()
        return processed