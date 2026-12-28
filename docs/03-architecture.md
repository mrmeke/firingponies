# 3. System architecture and schema

```mermaid
flowchart LR
  subgraph Sources
    A[Licensed race feeds]
    B[NWS weather]
    C[RSS news]
    D[CSV bundle / research data]
  end
  subgraph Python
    P[Provider adapters + licence gate]
    I[Ingestion: validate, upsert, quality checks]
    W[Scheduled worker]
    F[As-of features]
    M[Models, calibration, Monte Carlo]
    B2[Backtester]
    R[Risk controls + audit]
    API[FastAPI]
  end
  A & B & C & D --> P --> I --> PG[(PostgreSQL)]
  W --> P
  PG --> F --> M --> PG
  M --> B2 --> PG
  PG --> API
  R <--> PG
  API <--> R
  API <--> RD[(Redis: cache, locks)]
  W <--> RD
  API --> UI[Next.js dashboard]
```

## Decisions that shape everything else

**1. Every fact carries the time it became knowable.** `known_at` is separate from when the event happened
and from when we ingested it. Features are built `as_of` a decision time and can only join rows with
`known_at` before it. If a source gives no timestamp we impute one and set `known_at_imputed`.

**2. Prices have a kind.** `morning_line`, `indicative` (live, will change), `final` (after betting closed)
and `official payout` are different things and never share a column without a label. A strategy may decide
on the first two only. Settlement uses the last two only.

**3. Providers pass a licence gate.** Each adapter declares its licence status, permitted uses and
retention. `allowed` runs; `caution` needs explicit acknowledgement in config; `blocked` has no fetch code.

**4. One clock.** Code asks `Clock` for the time. *Replay mode* pins it to a past date so real historical
cards can drive the dashboard without pretending they are upcoming. The UI shows a permanent banner.

**5. No real-money path exists.** `paper_bets.mode` has a database constraint allowing only `paper`.
There is no wagering-account integration to switch on by accident.

**6. Race-level probability.** Models output a distribution over the runners in a race that sums to one,
not independent per-horse scores.

## Schema

```mermaid
erDiagram
  tracks ||--o{ races : hosts
  tracks ||--o{ takeout_schedules : charges
  races ||--o{ entries : has
  horses ||--o{ entries : runs
  people ||--o{ entries : "rides / trains"
  entries ||--o| results : finishes
  entries ||--o{ odds_snapshots : priced
  entries ||--o{ pool_snapshots : backed
  entries ||--o{ sectionals : timed
  races ||--o{ entry_changes : "scratches, equipment"
  races ||--o{ payouts : pays
  horses ||--o{ workouts : trains
  news_items ||--o{ news_claims : asserts
  model_runs ||--o{ predictions : makes
  entries ||--o{ predictions : for
  backtests ||--o{ backtest_bets : records
  paper_accounts ||--o{ paper_bets : places
  paper_accounts ||--o{ risk_limits : bound_by
  paper_accounts ||--o{ cooling_off_periods : pauses
```

Also: `weather_forecasts`, `raw_documents` (hash of every payload ingested), `data_quality_issues`,
`job_runs`, and `audit_log`, which is hash-chained and protected by a trigger that rejects updates and
deletes.

Source of truth: `backend/src/firingponies/orm.py` and the Alembic migrations.

## Services

| Service | Role |
|---|---|
| `api` | FastAPI. Reads are open on localhost; writes need `FP_API_KEY` when set. |
| `worker` | APScheduler. Each job takes a Redis lock, so extra workers do not double-run, and writes `job_runs`. |
| `web` | Next.js. Calls the API server-side, so the key never reaches the browser. |
| `postgres`, `redis` | Storage; cache and locks. Redis loss is tolerable: the API degrades to uncached. |

## Not chosen

- **Kafka, Airflow, a feature store**: unjustified at this volume.
- **PyMC/Stan**: a Laplace approximation to a conditional logit is fast enough to refit in every
  walk-forward fold, and is checked against known truth in tests.
- **Deep learning**: too little data to justify it.
