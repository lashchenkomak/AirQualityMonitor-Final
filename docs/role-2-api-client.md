# Роль 2: отримання й нормалізація даних Open-Meteo

Модуль паралельно отримує погодинні дані активних станцій і перетворює
паралельні масиви Open-Meteo на окремі записи для функції
`app.services.record_writer.save_records`.

## Встановлення й перевірка

Python 3.12+. З кореня репозиторію, після активації `.venv`:

```bash
python -m pip install -r requirements.txt
python -m pytest -q tests/test_air_quality_client.py tests/test_ingestion.py
python -m scripts.fetch_air_quality
python -m scripts.fetch_air_quality --station-id 1
python -m scripts.fetch_air_quality --save
```

Для команд `fetch_air_quality` потрібні налаштований `.env`, запущений
PostgreSQL, застосовані міграції й сидер станцій. Тести клієнта працюють без
БД і без справжніх HTTP-запитів.

## Спільний сервіс збору

Погодинне завдання планувальника і ручна команда `fetch_air_quality --save`
використовують один сервіс `app/services/ingestion_service.py`:

```python
from app.services.ingestion_service import ingest
from app.services.station_reader import load_active_stations

stations = load_active_stations()
result, stats = ingest(stations, save=True)
print(stats)          # {"upserted": ..., "incidents": ...}
print(result.errors)
print(result.empty_stations)
```

`ingest` отримує дані, зберігає їх пакетами по 500 записів, запускає
детекцію інцидентів (роль 5) і ставить листи в чергу (роль 6). Якщо
детекція впала, виміри залишаються збереженими, а помилка пишеться в журнал;
наступний запуск знайде інциденти й поставить пропущені листи.
З `save=False` сервіс лише отримує дані й нічого не пише в базу.

Сам HTTP-клієнт можна використовувати й окремо:

```python
import asyncio

from app.services.air_quality_client import AirQualityClient

result = asyncio.run(AirQualityClient().fetch(stations))
rows = result.to_records()
```

В асинхронній функції — `result = await AirQualityClient().fetch(stations)`,
без `asyncio.run()`. `load_active_stations()` читає лише станції з
`is_active=true`. Клієнт не залежить від SQLAlchemy: йому можна передати
власний список `StationDTO(id, name, latitude, longitude)`.

## Формат даних для збереження

| Поле Open-Meteo | Поле БД | Тип Python |
| --- | --- | --- |
| ID з нашої таблиці станцій | station_id | int |
| time | recorded_at | datetime з timezone.utc |
| pm2_5 | pm2_5 | Decimal або None |
| pm10 | pm10 | Decimal або None |
| nitrogen_dioxide | no2 | Decimal або None |
| ozone | o3 | Decimal або None |
| carbon_monoxide | co | Decimal або None |
| european_aqi | aqi | int або None |

`to_records()` зберігає типи datetime/Decimal для функції запису.
`to_json()` призначений для перегляду: дата й Decimal стають рядками.

## Правила обробки

- Запитуються вчорашні й сьогоднішні години в UTC, час — Unix timestamp.
- Повертаються лише години до поточної години UTC включно (прогноз не зберігається).
- Це модельні дані CAMS/Open-Meteo, а не прямі виміри фізичних датчиків.
- Концентрації надходять у мкг/м³, індекс — European AQI (EAQI).
- Відсутній показник лишається None; нуль лишається нулем.
- Повністю порожні години пропускаються. Станція без придатних записів потрапляє в `empty_stations`.
- Різна довжина масивів, відсутні поля, неправильні одиниці, повторювані години,
  від'ємні й завеликі для БД значення вважаються помилкою станції.
- Одночасно виконується не більше п'яти запитів через один HTTP-клієнт.
- На спробу відводиться до 15 секунд; для мережевих помилок, HTTP 408 і 5xx — до трьох спроб.
- HTTP 429 та інші 4xx одразу повертаються як помилка, без частих повторів.
- Помилка одного міста не скасовує успішні результати інших.

## Ручна команда й коди завершення

Без `--save` команда лише читає станції й показує нормалізовані дані.
З `--save` вона робить те саме, що й погодинне завдання: зберігає дані,
шукає інциденти й ставить листи в чергу, та виводить кількість нових інцидентів.
`records_upserted` — кількість оброблених записів, включно з оновленнями.
За часткового збою успішні станції зберігаються, помилки виводяться окремо.
Код 0 — усі запитані станції успішні, 1 — помилка або порожня станція,
2 — неправильні аргументи командного рядка.

## Межі відповідальності

Роль 2: HTTP-клієнт, нормалізація, DTO, діагностика й тести.
Роль 1: схема БД, правила збереження й UPSERT.
Роль 4: розклад запуску, агрегація й очищення.
Роль 5: детекція інцидентів. Роль 6: черги листів і експорту.
Роль 7: вебінтерфейс і REST API для читання збережених даних.

## Примітки

`save_records()` під час оновлення перезаписує поля значеннями None, якщо
нове значення відсутнє. Це свідоме правило власника функції збереження.

## Джерела

- [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api)
- [HTTPX AsyncClient](https://www.python-httpx.org/async/)
- [CAMS](https://atmosphere.copernicus.eu/)

У підвалі вебінтерфейсу й у PDF-звіті вказано джерело даних — Open-Meteo
(модель CAMS) — відповідно до умов постачальника.
