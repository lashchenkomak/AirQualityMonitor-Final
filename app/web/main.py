"""Web interface (Student 7: controllers and templates).

Run:  uvicorn app.web.main:app --reload
Open: http://127.0.0.1:8000
"""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.web.deps import templates
from app.web.routes import api, archive, dashboard, exports, incidents, stations, subscriptions

app = FastAPI(
    title="Air Quality Monitor",
    description=(
        "Сервіс екологічного моніторингу якості повітря. REST API для "
        "аналітичних даних: станції, погодинні виміри, добові підсумки, "
        "журнал інцидентів. Дати — за київським часом, концентрації — у мкг/м³."
    ),
    version="1.0.0",
)

app.mount(
    "/static",
    StaticFiles(directory=Path(__file__).resolve().parent / "static"),
    name="static",
)

app.include_router(api.router)
app.include_router(dashboard.router)
app.include_router(archive.router)
app.include_router(exports.router)
app.include_router(incidents.router)
app.include_router(stations.router)
app.include_router(subscriptions.router)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/"):
        # REST API clients get JSON, the web UI gets the HTML error page.
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    detail = exc.detail if exc.status_code == 404 and exc.detail != "Not Found" else None
    return templates.TemplateResponse(
        request,
        "error.html",
        {"status": exc.status_code, "detail": detail or "Сторінку не знайдено"},
        status_code=exc.status_code,
    )
