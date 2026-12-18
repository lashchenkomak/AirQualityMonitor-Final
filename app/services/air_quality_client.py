import asyncio
import logging
import math
from datetime import datetime, timezone

import httpx

from app.services.air_quality_dto import FetchResult, StationDTO
from app.services.air_quality_normalizer import FIELD_MAP, normalize_response


logger = logging.getLogger(__name__)
API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


class AirQualityClient:
    def __init__(
        self,
        timeout: float = 15,
        attempts: int = 3,
        concurrency: int = 5,
        retry_delay: float = 1,
        transport=None,
    ):
        if timeout <= 0 or attempts < 1 or concurrency < 1 or retry_delay < 0:
            raise ValueError("Некорректные настройки HTTP-клиента")
        self.timeout = timeout
        self.attempts = attempts
        self.concurrency = concurrency
        self.retry_delay = retry_delay
        self.transport = transport

    async def fetch(
        self,
        stations: list[StationDTO],
        now: datetime | None = None,
    ) -> FetchResult:
        if len({station.id for station in stations}) != len(stations):
            raise ValueError("ID станций не должны повторяться")
        moment = now if now is not None else datetime.now(timezone.utc)
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError("now должен содержать часовой пояс")
        cutoff = moment.astimezone(timezone.utc).replace(
            minute=0, second=0, microsecond=0,
        )
        result = FetchResult()
        if not stations:
            return result

        semaphore = asyncio.Semaphore(self.concurrency)

        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout, connect=min(5, self.timeout)),
            limits=httpx.Limits(max_connections=self.concurrency),
            headers={"Accept": "application/json"},
            transport=self.transport,
        ) as http:
            async def fetch_one(station):
                async with semaphore:
                    try:
                        if station.id <= 0:
                            raise ValueError("ID станции должен быть положительным")
                        if not (
                            math.isfinite(station.latitude)
                            and math.isfinite(station.longitude)
                            and -90 <= station.latitude <= 90
                            and -180 <= station.longitude <= 180
                        ):
                            raise ValueError("Некорректные координаты станции")

                        payload = await self._request(http, station)
                        records = normalize_response(station.id, payload, cutoff)
                        logger.info("Station %s: %s records", station.id, len(records))
                        return station.id, records, None
                    except (httpx.HTTPError, TimeoutError, ValueError) as exc:
                        error = str(exc) or type(exc).__name__
                        logger.error("Station %s: %s", station.id, error)
                        return station.id, [], error

            results = await asyncio.gather(*(fetch_one(s) for s in stations))

        for station_id, records, error in results:
            if error is not None:
                result.errors[station_id] = error
            elif not records:
                result.empty_stations.append(station_id)
            else:
                result.records.extend(records)

        return result

    async def _request(self, http: httpx.AsyncClient, station: StationDTO):
        params = {
            "latitude": station.latitude,
            "longitude": station.longitude,
            "hourly": ",".join(FIELD_MAP),
            "timezone": "GMT",
            "timeformat": "unixtime",
            "past_days": 1,
            "forecast_days": 1,
        }

        for attempt in range(1, self.attempts + 1):
            try:
                response = await asyncio.wait_for(
                    http.get(API_URL, params=params), timeout=self.timeout,
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                # 429 и прочие постоянные ошибки не повторяем немедленно.
                if status != 408 and status < 500:
                    raise
                if attempt == self.attempts:
                    raise
            except (httpx.RequestError, TimeoutError):
                if attempt == self.attempts:
                    raise

            logger.warning("Station %s: retry after attempt %s", station.id, attempt)
            await asyncio.sleep(self.retry_delay * attempt)