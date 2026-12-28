# Firing Ponies

A research platform for horse racing in several countries. It stores complete race results, rates horses with its own formulas,
forecasts races with calibrated probabilities, and tests those forecasts honestly against the betting market.

**It is for research and paper betting only. It cannot place a real bet.**

> **Important:** Historical profitability does not establish future profitability. Pari-mutuel takeout and changing odds can
> materially reduce apparent model performance.

## What it holds

| | |
|---|---|
| Races with a complete field and an official result | 177,263 |
| Runners in them | 1,842,755 |
| Countries and tracks | 35 and 513 |
| Dates | January 2015 to December 2026 |

Britain, Ireland, France and South Korea have full programmes. Elsewhere it is mostly the bigger races.
[Coverage and quality](docs/12-coverage-and-quality.md) has every country, field and known problem.

The data are not in this repository, because their owners' terms differ. The
[source register](docs/11-source-register.md) lists each one with its rights.

## What the tests found

Six locked final tests, each scored once, on races no model had seen:

| Racing | Races | Beat the best early forecast? | Beat plain logistic regression? | Beat the final odds? | Return on our top pick |
|---|---:|---|---|---|---:|
| South Korea, thoroughbreds | 888 | Yes, past form | Yes | **No** | -16.9% |
| South Korea, Jeju ponies | 368 | Yes, past form | No clear difference | **No** | -23.4% |
| France, trotting | 4,338 | Yes, the price 30 minutes before | Yes | **No** | -8.4% |
| France, flat | 2,219 | Yes, the price 30 minutes before | Yes | **No** | -7.9% |
| Britain and Ireland, flat | 6,785 | Yes, past form | Yes | **No** | -11.7% |
| Britain and Ireland, jumps | 3,288 | Yes, past form | Yes | **No** | -16.2% |

- **The forecasts are sound.** When the model says 20%, the horse wins about 20% of the time.
- **They do not make money.** No strategy that a person could have followed showed a return that is reliably above zero.
- **The final odds know more than the model.** Adding the model to them gave no measurable improvement in any final test.
- **Value betting could only be tested in France**, the one place with a price from before the race. It returned -21.1% on
  trotting and -0.2% on flat racing. The flat figure could truly be anywhere from -18% to +20%, so it shows no edge.

[All results](docs/reports/README.md), with intervals, calibration and every model compared.

## Start

```bash
cp .env.example .env
```

```bash
docker compose up -d --build
```

Then open <http://127.0.0.1:3000>. [Installing and running](docs/14-operations.md) covers loading the history, running
without Docker, the scheduled jobs and backups.

For live Korean cards and results you need a free key from the Korean government's data portal.
[Korean racing](docs/10-korea.md) gives each step.

## The dashboard

| Page | Shows |
|---|---|
| Races | Today, coming days and past days, filtered by country, track, class, distance, surface and kind of racing |
| Race | Card, forecasts with ranges, own ratings side by side, odds, news, weather and the result once run |
| Horses, People | Past runs and ratings. Jockey and trainer records |
| Odds | How prices moved, and final prices against official payouts |
| News | Items from your feeds, marked official, reported or rumour, with conflicts flagged |
| Models, Backtests | How accurate the forecasts were, and what betting on them would have returned |
| Paper betting | Practice accounts with limits, breaks and a sealed log |
| Data | Every source, scheduled job and open quality problem |

## How it is kept honest

- Every fact carries the time it became known. A forecast sees only what was known ten minutes before the start.
- Only races with every starter listed can train a model or settle a test. Lists of winners or the first five are kept as history.
- Early odds, final odds and official payouts are stored apart. Final odds never choose a bet.
- Models are tested by walking forward through time. A final period is locked away and scored once.
- Nothing missing is filled with an invented value.

## Documents

| | |
|---|---|
| [1. Data providers](docs/01-data-providers.md) | [2. Feasibility and assumptions](docs/02-feasibility.md) |
| [3. Architecture](docs/03-architecture.md) | [4. Audit and roadmap](docs/04-roadmap.md) |
| [5. Validation protocol](docs/05-validation-protocol.md) | [6. Risk controls](docs/06-risk-controls.md) |
| [7. Limitations and open issues](docs/07-limitations.md) | [8. Loading your own files](docs/08-csv-format.md) |
| [9. Ratings](docs/09-ratings.md) | [10. Korean racing](docs/10-korea.md) |
| [11. Source register](docs/11-source-register.md) | [12. Coverage and quality](docs/12-coverage-and-quality.md) |
| [13. Data dictionary](docs/13-data-dictionary.md) | [14. Installing and running](docs/14-operations.md) |
| [Test reports](docs/reports/) | |

## Layout

| Folder | Holds |
|---|---|
| `backend/` | Python: sources, database, ratings, models, tests of them, API and scheduled worker |
| `frontend/` | The dashboard, in Next.js and TypeScript |
| `docs/` | Everything above |
