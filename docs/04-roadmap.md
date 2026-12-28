# 4. Audit and roadmap

Audited on 28 December 2026, before the upgrade to a multi-country platform.

## The seven supplied files

| File | What it holds | How it is used |
|---|---|---|
| `Racing_2024-2026_Expanded_Results.csv` | 789 runner rows from 188 races | The source for everything below |
| `Regional_Stakes_Winners.csv` | Winners only | Already inside the expanded file, so not counted again |
| `Regional_Qualifiers_Top_Finishers.csv` | First few finishers | Already inside the expanded file, so not counted again |
| `Race_Index.csv` | One row per race | Checked against the expanded file |
| `Source_Register.csv` | Where the rows came from | Folded into the [source register](11-source-register.md) |
| `Download_Korea_Results.py` | A downloader for two Korean services | Replaced by `fp kra-backfill`. See below |
| `README.md` | Notes on the pack | Read, and its warnings kept |

**The three result files are one dataset, not three.** After matching on race and horse:

| Races | Count | Use |
|---|---:|---|
| First few finishers only | 125 | Shown as history. Never trained on, never bet on |
| Winner only | 54 | Kept as reference results |
| Triple Crown races already loaded with full fields | 9 | Not loaded twice |
| **Total** | **188** | |

So the pack adds **no complete race field**. Fields filled in: surface 21%, going 15%, class 63%, jockey and trainer 21%,
odds or payouts 15%, finishing time 8%. Parts of it come from Wikipedia (CC BY-SA 4.0), which must be credited if passed on.

`Download_Korea_Results.py` is careful code: it needs a key, resumes, checks page totals and reports a refused login. It
had never been run against the live service. It was replaced because:

- its four addresses stop at the service name, while each request also needs an operation name, such as `API186_1/SeoulRace_1`
- it covers four services, without race cards, turnover, horse profiles or the main results service
- it does not count calls against the daily limit, wait and retry when the service is busy, or refresh a month already saved
- it writes separate CSV files, with nothing linking a race, its card, its runners and its dividends

## The platform as it stood

| Area | Found | Done about it |
|---|---|---|
| Data | 4,484 races from March 2019 with no names for tracks, no jockeys, trainers or times, plus 9 Triple Crown races | 177,263 complete races from 35 countries |
| Incomplete fields | Nothing marked a race as incomplete | Every source must state its coverage, and the claim is checked against the official number of runners |
| Kinds of racing | Told apart by breed only | Separate discipline: thoroughbred, quarter horse, harness, pony, jumps, Arabian |
| Raw records | Only a hash of each file was kept | The files themselves are kept, and the database refuses edits to their records |
| Ratings | None of its own. 30 published figures shown for reference | Speed, variant, pace, class, strength, form and suitability, each with sample size and method |
| Models | Four models and an ensemble | Eight models and an ensemble, compared with plain logistic regression |
| Final test | None: every result was seen during development | A locked period for each country, scored once |
| Duplicates | No check between sources | The same race from two sources is reported and counted once |
| Unproven assumptions | 17% takeout everywhere | Measured from the odds: Korea 20.0%, France 16.5%, then 15.5% from 2026 |
| Looking ahead | Guarded by timestamps and tests. No leak found | Also tested on real data by scrambling every later result |
| Licensing | Gate in place. Equibase, DRF, FanDuel, TwinSpires and NYRA blocked | Kept. Your statement of authorisation is recorded, but it does not open a paywall or replace a feed |
| Dashboard | Not built | Built |

What worked was kept: the time-stamped schema, licence gate, settlement, paper ledger, limits and audit log.

## Roadmap

| Order | Step | State |
|---|---|---|
| 1 | Data quality rules, coverage levels, raw store | Done |
| 2 | Full-field results | Done for Britain, Ireland, France and Korea. Bigger races only elsewhere |
| 3 | Korean API | Written and tested. **Waiting for your free key** |
| 4 | Regional US tracks | Partly. Needs an Equibase feed or export |
| 5 | Other countries | Bigger races loaded for 31 countries |
| 6 | Ratings | Done |
| 7 | Models | Done |
| 8 | Validation | Done. See the [reports](reports/) |
| 9 | Dashboard, scheduled updates, containers | Done |

## What should come next

Each step has a test. Start the next one when the test passes, not because the last result looked good.

| Step | Test |
|---|---|
| Register the Korean key and run `fp kra-backfill` | `fp kra-check` passes for all ten services, and `fp kra-cross-check` finds no unexplained difference |
| Let the worker forecast Korean cards before each meeting | 30 race days with no unresolved critical data problem |
| Compare those stored forecasts with the results | At least 1,000 races forecast before the start, and accuracy in line with the final test |
| Get an Equibase feed or export | Complete fields for the 22 priority US tracks |
| Get an authorised source of odds before the race | Measured drift between the price seen and the final price |
| Decide in writing whether any of it is worth more than paper betting | Real money stays outside this software |
