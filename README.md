# Air Quality Monitor

**Курсовий проєкт №7.** Сервіс екологічного моніторингу якості повітря,
агрегація часових рядів та алертинг аномалій.

## Призначення

Система щогодини забирає з Open-Meteo показники PM2.5, PM10, NO₂, O₃, CO
та European AQI для міст України і зберігає їх як часовий ряд у
партиційованій таблиці PostgreSQL. Щоночі погодинні дані згортаються в
добові підсумки (середнє, мінімум і максимум), а записи старші за 60 днів
видаляються. Після кожного збору система шукає перевищення критичних порогів,
смог (кілька речовин одночасно вище критичного порогу) та аномальні стрибки
відносно ковзного середнього. Підписники отримують лист про небезпечне
забруднення, а вебінтерфейс показує дашборд, архів, журнал інцидентів,
керування станціями й підписками та експорт звітів у CSV/PDF. Для інших
систем є REST API з документацією Swagger.

## Технології

Завдання сформульоване для Laravel. Команда реалізувала ті самі вимоги на
Python; відповідність така:

| Вимога завдання (Laravel) | Реалізація в проєкті |
|---|---|
| Laravel-застосунок, контролери | FastAPI, роутери в `app/web/routes/` |
| Eloquent ORM | SQLAlchemy 2, моделі в `app/models/` |
| Міграції | Alembic, `alembic/versions/` |
| Сидери | `scripts/seed_stations.py`, `scripts/seed_thresholds.py`, `scripts/seed_demo_data.py` |
| Blade-шаблони | Jinja2, `app/web/templates/` |
| Artisan-команди | консольні модулі `python -m scripts.…` |
| Laravel Scheduler | APScheduler (`scripts/run_scheduler.py`) |
| `Http::pool` | HTTPX + asyncio, паралельні запити до Open-Meteo |
| Черги (Queues) і воркер | таблиці `notification_queue` / `export_jobs` + воркер `app.services.role6_scheduler` |
| Mail-шаблони, PDF | Mako-шаблони + xhtml2pdf (шрифт DejaVu для кирилиці) |
| API Resources | Pydantic-схеми в `app/web/schemas.py` |

Версії: Python 3.12+, PostgreSQL 17 (Docker), FastAPI, SQLAlchemy 2,
Alembic, psycopg 3, APScheduler 3, HTTPX, Jinja2, Mako, xhtml2pdf.

## Як це працює

```text
Open-Meteo ──► збір щогодини (:05) ──► air_quality_records (партиції по місяцях)
                    │
                    └─► детекція інцидентів ──► incidents ──► notification_queue ──► воркер ──► SMTP
                        (та сама транзакція: інцидент і лист зберігаються разом)

00:15 за Києвом ──► добова агрегація (вчора + 2 дні назад + усі пропущені дні)
                └─► очищення погодинних записів > 60 днів (лише днів, для яких уже є підсумок)

Вебінтерфейс / REST API ──► читають таблиці;  експорт ──► export_jobs ──► воркер ──► CSV/PDF
```

**Час.** Усі моменти часу зберігаються в UTC. Календарна доба системи —
доба за київським часом (Europe/Kyiv), включно з переходами на літній і
зимовий час (доба буває 23 або 25 годин). Спільні функції — у `app/timeutils.py`.

**Листи.** Лист надсилається лише про небезпечні інциденти: PM2.5, PM10,
NO₂, O₃ вище критичного порогу та смог. Аномальні стрибки показуються в
інтерфейсі, але листів не створюють. Один епізод забруднення на станції —
один лист кожному підписнику з переліком усіх активних небезпечних показників.
Повторний лист тому самому адресату про той самий інцидент заборонений
унікальним обмеженням у базі.

## Структура

```text
app/
  database.py            підключення до PostgreSQL (DATABASE_URL з .env)
  timeutils.py           київський час, межі доби
  labels.py              українські назви показників і рівнів небезпеки
  models/                SQLAlchemy-моделі всіх таблиць
  services/              бізнес-логіка ролей 1–6
  templates/             Mako-шаблони листа й PDF-звіту + шрифти DejaVu
  web/                   вебінтерфейс і REST API (FastAPI, Jinja2, static)
alembic/versions/        міграції (одна голова)
scripts/                 консольні команди: сидери, збір, агрегація, очищення, планувальник, перевірки
tests/                   автотести (pytest)
docs/                    документація кожної ролі
docker-compose.yml       PostgreSQL 17 + Adminer
```

## Ролі

| Роль | Зона відповідальності | Код | Документація |
|---|---|---|---|
| 1. DB Architect & Time-Series | Моделі, міграції, партиціювання, сидери | `app/models/`, `alembic/`, `app/services/record_writer.py`, `scripts/seed_*.py` | [role-1-database](docs/role-1-database.md), [role-1-integration](docs/role-1-integration.md) |
| 2. Air Quality API Client | Паралельний опит Open-Meteo, розбір масивів у DTO | `app/services/air_quality_*.py`, `app/services/station_reader.py`, `scripts/fetch_air_quality.py` | [role-2-api-client](docs/role-2-api-client.md) |
| 3. Scheduler & Ingestion | Погодинний збір і пакетний upsert | спільний сервіс `app/services/ingestion_service.py`, використовують ролі 2 і 4 | [role-2-api-client](docs/role-2-api-client.md), [role-4-rollup-scheduler](docs/role-4-rollup-scheduler.md) |
| 4. Data Rollup & Retention | Добова агрегація, очищення > 60 днів, планувальник | `app/services/rollup_service.py`, `app/services/scheduler_service.py`, `scripts/aggregate_daily.py`, `scripts/cleanup_old_records.py`, `scripts/run_scheduler.py` | [role-4-rollup-scheduler](docs/role-4-rollup-scheduler.md) |
| 5. Incident & Anomaly Engine | Перевищення порогів, смог, стрибки відносно ковзного середнього (віконна функція), без дублювання | `app/services/incident_service.py` | [role-5-incidents](docs/role-5-incidents.md) |
| 6. Notifications & Export | Черга листів, CSV/PDF-звіти у фоні | `app/services/notification_service.py`, `app/services/incident_notification_hook.py`, `app/services/export_service.py`, `app/services/role6_scheduler.py`, `app/templates/` | [role-6-notifications-exports](docs/role-6-notifications-exports.md) |
| 7. Controllers & Views | Дашборд, архів, інциденти, станції, підписки, експорт, REST API | `app/web/` | [role-7-web](docs/role-7-web.md) |

## Встановлення

Потрібні: Python 3.12 або новіший, Docker Desktop (для PostgreSQL), Git.

### Windows (PowerShell)

```powershell
cd AirQualityMonitor
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Якщо PowerShell забороняє запуск скриптів, команди нижче вже викликають
програми з `.venv` напряму, тому активувати середовище не обов'язково.

### macOS (Terminal)

```bash
cd AirQualityMonitor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
open -e .env
```

Далі на macOS використовуйте ті самі команди, що й для Windows, але без
префікса `.\.venv\Scripts\` (після `source .venv/bin/activate` достатньо
`python`, `alembic`, `uvicorn`).

### PyCharm

1. **File → Open** і вибрати папку `AirQualityMonitor`.
2. **Settings → Project → Python Interpreter → Add Interpreter → Add Local
   Interpreter → Virtualenv → New**, базовий інтерпретатор Python 3.12+,
   розташування `.venv` у папці проєкту.
3. Відкрити `requirements.txt` і погодитися на встановлення залежностей
   (або виконати `pip install -r requirements.txt` у вкладці Terminal).
4. Конфігурації запуску (**Run → Edit Configurations → + → Python**):
   - вебінтерфейс: *Module name* `uvicorn`, *Parameters* `app.web.main:app --reload`;
   - планувальник: *Module name* `scripts.run_scheduler`;
   - воркер черг: *Module name* `app.services.role6_scheduler`.
   *Working directory* — корінь проєкту.
5. Тести: правий клік на папці `tests` → **Run 'pytest in tests'**.

## Налаштування `.env`

| Змінна | Призначення |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | облікові дані контейнера PostgreSQL |
| `DATABASE_URL` | рядок підключення; пароль має збігатися з `POSTGRES_PASSWORD` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | поштовий сервер для листів |
| `EMAIL_MAX_ITER` | скільки разів повторювати невдалу відправку (типово 5) |
| `EMAIL_RETRY_MINUTES` | пауза між спробами, хвилин (типово 10) |
| `ROLE6_SCHEDULER_INTERVAL` | як часто воркер перевіряє черги, секунд (типово 15) |

**SMTP через Gmail.** Увімкнути двоетапну перевірку в акаунті Google,
створити «Пароль застосунку» (Google Account → Security → App passwords) і
вписати 16 символів без пробілів у `SMTP_PASSWORD`. `SMTP_HOST=smtp.gmail.com`,
`SMTP_PORT=587`, `SMTP_USER` і `MAIL_FROM` — ваша адреса Gmail. Без SMTP
листи лишаються в черзі зі статусом помилки й повторюються за правилами вище.

## База даних (Docker)

```powershell
docker compose up -d
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m scripts.seed_stations
.\.venv\Scripts\python.exe -m scripts.seed_thresholds
```

PostgreSQL: `localhost:55432`, Adminer (перегляд таблиць у браузері):
`http://localhost:8081`, сервер `db`.

Перевірка установки з нуля (створює й видаляє окрему тестову базу):

```powershell
.\.venv\Scripts\python.exe -m scripts.check_fresh_install
.\.venv\Scripts\python.exe -m scripts.check_partitioning
```

## Дані

**Справжні виміри з Open-Meteo** (потрібен інтернет):

```powershell
.\.venv\Scripts\python.exe -m scripts.fetch_air_quality --save
.\.venv\Scripts\python.exe -m scripts.aggregate_daily
```

`fetch_air_quality --save` робить те саме, що й погодинне завдання
планувальника: зберігає виміри, запускає детекцію інцидентів і ставить листи
в чергу. Без `--save` команда лише показує отримані дані й нічого не пише в базу.

**Демонстраційні дані** (лише для порожньої бази, для показу інтерфейсу):

```powershell
.\.venv\Scripts\python.exe -m scripts.seed_demo_data
```

Створює 15 днів погодинних вимірів, добові підсумки й справжні інциденти,
знайдені тим самим механізмом детекції.

## Запуск

Кожен процес — в окремому вікні терміналу:

```powershell
# Вебінтерфейс і API: http://127.0.0.1:8000
.\.venv\Scripts\uvicorn.exe app.web.main:app --reload

# Планувальник: збір щогодини о :05, агрегація й очищення о 00:15 за Києвом
.\.venv\Scripts\python.exe -m scripts.run_scheduler

# Воркер черг: відправка листів і генерація CSV/PDF
.\.venv\Scripts\python.exe -m app.services.role6_scheduler
```

`run_scheduler --run-now` одразу виконує один збір і нічне обслуговування,
а потім працює за розкладом.

## Вебінтерфейс

| Сторінка | Що показує |
|---|---|
| `/` | Дашборд: AQI по містах, графіки за добу, мапа станцій, активні інциденти |
| `/archive` | Архів добових підсумків (середнє, мін., макс.) з фільтрами й графіком, експорт |
| `/incidents` | Журнал інцидентів: перевищення, смог, аномальні стрибки; фільтри за станцією, статусом і періодом |
| `/stations` | Список станцій, додавання, редагування, вимкнення, видалення |
| `/subscriptions` | Підписка на листи про небезпечне забруднення |
| `/exports/{id}` | Стан задачі експорту й завантаження файлу |

Інтерфейс адаптивний: перевірено ширини від 320 до 1440 пікселів.

## REST API

Документація Swagger: `http://127.0.0.1:8000/docs`. Усі відповіді — JSON,
час — за Києвом (ISO 8601 зі зміщенням).

| Метод і шлях | Параметри | Відповідь |
|---|---|---|
| `GET /api/stations` | `active` | список станцій |
| `GET /api/stations/{id}` | — | одна станція або 404 |
| `GET /api/measurements` | `station_id`, `date_from`, `date_to`, `page`, `per_page` | погодинні виміри, сторінками |
| `GET /api/measurements/latest` | `station_id` | останній вимір кожної станції |
| `GET /api/daily-summaries` | `station_id`, `date_from`, `date_to`, `page`, `per_page` | добові підсумки |
| `GET /api/incidents` | `station_id`, `status` (`all`/`active`/`resolved`), `pollutant`, `date_from`, `date_to`, `page`, `per_page` | журнал інцидентів |

Посторінкові відповіді мають вигляд
`{"items": [...], "total": N, "page": 1, "per_page": 50, "pages": M}`;
`per_page` — від 1 до 500. Помилки: 404 — немає станції, 422 — неправильні
параметри (наприклад, `date_from` пізніше за `date_to`).

## Тести

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Тести, яким потрібна база, працюють з базою з `.env` і пропускаються, якщо
вона недоступна. Перед запуском виконайте `alembic upgrade head`. Тести
створюють власні тимчасові станції й видаляють їх після себе. Листи в тестах
не надсилаються.

## Корисні команди

| Команда | Що робить |
|---|---|
| `python -m scripts.check_database` | Перевірка підключення до БД |
| `python -m scripts.check_fresh_install` | Установка з нуля в тимчасову базу й перевірка схеми |
| `python -m scripts.check_partitioning` | Перевірка партицій `air_quality_records` |
| `python -m scripts.fetch_air_quality --station-id 1` | Перегляд відповіді Open-Meteo без збереження |
| `python -m scripts.fetch_air_quality --save` | Збір, збереження, детекція інцидентів, листи в чергу |
| `python -m scripts.aggregate_daily --date 2026-12-01` | Агрегація за конкретну дату (за Києвом) |
| `python -m scripts.cleanup_old_records --dry-run` | Скільки записів буде видалено |
| `python -m scripts.run_scheduler --run-now` | Планувальник з негайним першим циклом |
| `python -m scripts.demo_role6` | Демо черги листів і експорту |

## Якщо щось не працює

| Симптом | Що зробити |
|---|---|
| `connection refused` до `localhost:55432` | `docker compose up -d`, дочекатися статусу `healthy` (`docker compose ps`) |
| `password authentication failed` | пароль у `DATABASE_URL` не збігається з `POSTGRES_PASSWORD`; після зміни пароля видалити том: `docker compose down -v` |
| `relation ... does not exist` | не виконано `alembic upgrade head` |
| Порожній дашборд | немає станцій або вимірів: `seed_stations`, потім `fetch_air_quality --save` або `seed_demo_data` |
| Архів порожній | ще немає добових підсумків: `python -m scripts.aggregate_daily` |
| Листи не приходять | перевірити SMTP у `.env`, запустити воркер `app.services.role6_scheduler`, подивитися статус у таблиці `notification_queue` |
| Експорт «в очікуванні» | не запущено воркер `app.services.role6_scheduler` |
| Помилка 429 від Open-Meteo | перевищено ліміт запитів, повторити пізніше |
| `alembic` знаходить кілька голів | оновити код до останньої версії; у проєкті одна голова міграцій |
| Мапа без підкладки | немає доступу до тайлів OpenStreetMap (інтернет/фаєрвол) |
