# 14. Installing and running

Two ways: Docker for everything, or Python and Node on your own machine. Commands starting with `fp` are the platform's own.

## With Docker

Needs Docker with Compose v2, and about 10 GB of free disk: the full history takes 5 GB, the images the rest.

```bash
cp .env.example .env
```

```bash
docker compose up -d --build
```

Open <http://127.0.0.1:3000>. The pages are empty until you load data. Run any `fp` command like this:

```bash
docker compose run --rm worker fp coverage
```

On Linux the containers write to `backend/data` as user 1000. If your user has another number, run
`sudo chown -R 1000 backend/data` first.

If a port is taken, set `POSTGRES_PORT`, `API_PORT` or `WEB_PORT` in `.env`.

## Without Docker

Needs [uv](https://docs.astral.sh/uv/), Node 22.18 or later, PostgreSQL 16 and Redis 7. Create a database and user first, both
named as in the address below or changed in `backend/.env`.

```bash
cp .env.example backend/.env
```

```bash
cd backend && uv sync && uv run alembic upgrade head && uv run fp seed && uv run fp sources
```

The default database address is `postgresql+psycopg://fp:fp@localhost:5432/firingponies`. Change it with `FP_DATABASE_URL`.

Then start three programs, each in its own terminal:

```bash
cd backend && uv run uvicorn firingponies.api.main:app --port 8000
```

```bash
cd backend && uv run fp worker
```

```bash
cd frontend && npm ci && npm run build && npm run start
```

## Loading the history

The data are **not** in this repository. Download each file yourself, under your own rights to it, into `backend/data/downloads/`.
With Docker, put `docker compose run --rm worker` in front of each command.

| Step | File | Command |
|---|---|---|
| Korea, official | none: uses your key | `fp kra-backfill --start 2024-01`. See [Korean racing](10-korea.md) |
| Korea, stand-in | `horseai.sqlite.zst` from the [public copy](https://github.com/Purplusnow/horse.koreanblog.xyz) | `fp load-kra-copy data/downloads/horseai.sqlite.zst` |
| France | `data/source/raw.tar.gz` from [Hugging Face](https://huggingface.co/datasets/annaelmoussa/horse-racing-france) | `fp load-france data/downloads/raw.tar.gz` |
| Britain, Ireland and others | `raceform.parquet` from [Kaggle](https://www.kaggle.com/datasets/deltaromeo/horse-racing-results-ukireland-2015-2025) | `fp load-world data/downloads/raceform.parquet` |
| US, March 2019 | downloaded for you, with its hash checked | `fp fetch-ohenery` |
| US Triple Crown | your starter zip | `fp load-triple-crown data/downloads/<file>.zip` |
| Regional stakes | your acquisition pack zip | `fp load-pack data/downloads/<file>.zip` |
| Your own exports | see [the format](08-csv-format.md) | `fp ingest csv_bundle` |

Then name the sources in `.env` (`backend/.env` without Docker). Sources with unsettled terms need both lines:

```
FP_ENABLED_PROVIDERS=kra_copy,pmu_history,world_results,ohenery,triple_crown,regional_index
FP_ACKNOWLEDGED_PROVIDERS=kra_copy,pmu_history,world_results,ohenery
```

Once you have a Korean key, add `kra` to the first line. Load each source with its own key:

```bash
fp ingest kra_copy
```

Every load can be repeated safely. Nothing is stored twice, and a changed value is recorded as a correction.

## Working with it

| Task | Command |
|---|---|
| Rate every run held | `fp ratings` |
| Test the models by walking forward through history | `fp validate --breed thoroughbred --provider kra` |
| Write every test up, with an overview | `fp reports ../docs/reports` |
| Forecast the next seven days | `fp forecast --breed thoroughbred --provider kra` |
| Export everything to CSV, Parquet and DuckDB | `fp export` |
| Rewrite the coverage report | `fp coverage --out ../docs/12-coverage-and-quality.md` |
| Run one scheduled job now | `fp job quality` |
| Check the audit log | `fp verify-audit` |

`fp final-test` scores the locked period. **Each run uses it up a little.** The number of looks is counted and printed. Do not run
it to choose between ideas.

## What runs by itself

| Job | How often | What it does |
|---|---|---|
| `ingest_cards` | Checks every 5 minutes | Asks each source for new cards and results at its own pace: Korea every 30 minutes, your CSV folder every 5. Fixed archives are never asked |
| `settle` | Every minute | Settles paper bets |
| `ingest_news` | Every 10 minutes | Reads the feeds you named |
| `ingest_weather` | Hourly | US tracks with races coming up |
| `quality` | Hourly | Checks the data and raises alerts |
| `forecast` | Every 3 hours | Forecasts races not yet run |
| `korea_history` | Daily | Fills in past Korean months, up to 1,500 calls |
| `ratings` | Daily | Recalculates ratings |

Failed requests are tried again with growing pauses. Downloads resume where they stopped. Each job writes one line of JSON to
the log, and its last result shows on the **Data** page.

## Tests

```bash
cd backend && uv run pytest
```

Tests that need a database use a second one called `fp_test`. Create it, then bring it up to date with
`FP_DATABASE_URL=postgresql+psycopg://fp:fp@localhost:5432/fp_test uv run alembic upgrade head`. Without it those tests are
skipped, and the summary says so.

```bash
cd frontend && npm test && npm run typecheck
```

## Backup

The database is the only copy of paper bets, forecasts and the audit log. Copy it regularly:

```bash
docker compose exec -T postgres pg_dump -U fp -Fc firingponies > firingponies.dump
```

The history can be rebuilt from the downloaded files.

## Replaying a past day

Set `FP_REPLAY_AT` to a time such as `2025-09-28T11:18:00Z` and restart. The platform then shows only what was known at that
moment, which is a safe way to practise paper betting. Leave it empty for the present.
