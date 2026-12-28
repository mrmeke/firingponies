# 12. Data coverage and quality

Written by `fp coverage` from the database.

- **Verified races with a complete field and an official result**: 177,263
- **Runners in them**: 1,842,755
- **Countries**: 35. **Tracks**: 513
- **Dates**: 2015-01-01 to 2026-12-27
- **Races held with an incomplete field**: 154, never used to train or bet
- **Same race from two sources**: 3, counted once

A field is complete when the runners stored equal the number that officially ran, with a winner.

## By source

| Source | Racing | Races | Runners | First | Last |
|---|---|---:|---:|---:|---:|
| world_results | thoroughbred | 72,915 | 725,621 | 2015-01-01 | 2026-12-22 |
| pmu_history | harness | 32,304 | 412,883 | 2022-01-01 | 2026-05-05 |
| world_results | jumps | 30,787 | 282,444 | 2015-08-06 | 2026-12-22 |
| pmu_history | thoroughbred | 17,140 | 186,276 | 2022-01-02 | 2026-05-05 |
| kra | thoroughbred | 9,379 | 100,300 | 2021-08-08 | 2026-12-27 |
| pmu_history | jumps | 5,908 | 56,361 | 2022-01-01 | 2026-05-05 |
| kra | pony | 3,719 | 36,535 | 2021-08-20 | 2026-12-26 |
| ohenery | thoroughbred | 2,481 | 20,366 | 2019-03-04 | 2019-03-24 |
| ohenery | harness | 2,003 | 16,034 | 2019-03-04 | 2019-03-24 |
| pmu_history | arabian | 621 | 5,820 | 2022-01-13 | 2026-05-05 |
| triple_crown | thoroughbred | 9 | 115 | 2024-05-04 | 2026-06-06 |

## By country

| Country | Races | Tracks | First | Last |
|---|---:|---:|---:|---:|
| Great Britain | 60,488 | 63 | 2021-01-01 | 2026-12-22 |
| France | 55,973 | 127 | 2022-01-01 | 2026-05-05 |
| Ireland | 17,375 | 26 | 2021-01-01 | 2026-12-19 |
| South Korea | 13,098 | 4 | 2021-08-08 | 2026-12-27 |
| Hong Kong | 7,413 | 2 | 2015-01-25 | 2026-12-13 |
| United States | 6,242 | 58 | 2015-01-01 | 2026-12-13 |
| Not stated (2019 data, track names hidden) | 4,484 | 64 | 2019-03-04 | 2019-03-24 |
| Australia | 4,011 | 51 | 2015-01-01 | 2026-04-25 |
| United Arab Emirates | 2,464 | 5 | 2015-01-04 | 2026-12-18 |
| Japan | 1,544 | 21 | 2015-01-04 | 2026-04-26 |
| Germany | 724 | 17 | 2015-04-05 | 2026-04-25 |
| Canada | 496 | 4 | 2015-04-18 | 2026-12-05 |
| South Africa | 469 | 9 | 2015-01-10 | 2026-04-04 |
| Argentina | 427 | 3 | 2015-01-03 | 2026-02-07 |
| Italy | 384 | 8 | 2015-04-01 | 2026-04-25 |
| Brazil | 283 | 3 | 2015-01-20 | 2026-04-12 |
| New Zealand | 255 | 14 | 2015-01-01 | 2026-03-28 |
| Jersey | 212 | 1 | 2021-06-25 | 2025-08-25 |
| Chile | 203 | 3 | 2015-01-02 | 2026-02-01 |
| Bahrain | 151 | 2 | 2015-02-27 | 2026-04-24 |
| Sweden | 92 | 3 | 2015-05-12 | 2025-09-21 |
| Peru | 88 | 1 | 2015-01-11 | 2026-04-26 |
| Qatar | 70 | 2 | 2015-02-26 | 2026-02-14 |
| Uruguay | 70 | 1 | 2015-01-06 | 2026-01-06 |
| Turkey | 52 | 2 | 2015-09-05 | 2025-09-07 |
| Switzerland | 49 | 5 | 2015-07-29 | 2026-02-22 |
| Saudi Arabia | 49 | 1 | 2020-02-29 | 2026-02-14 |
| Norway | 37 | 1 | 2015-06-25 | 2025-08-24 |
| Denmark | 15 | 1 | 2015-06-28 | 2025-05-24 |
| Spain | 14 | 2 | 2015-08-15 | 2023-08-15 |
| Czechia | 13 | 2 | 2015-10-11 | 2025-10-12 |
| China | 10 | 1 | 2015-04-03 | 2017-04-02 |
| Belgium | 4 | 3 | 2017-03-06 | 2019-08-27 |
| Hungary | 3 | 1 | 2023-09-02 | 2025-09-07 |
| Singapore | 3 | 1 | 2015-05-17 | 2023-07-23 |
| Poland | 1 | 1 | 2025-09-28 | 2025-09-28 |
| Finland | 0 | 0 | none | none |

Outside Britain, Ireland, France and South Korea these are mostly each country's bigger races, not its full programme.

## Priority US tracks

| Track | Complete races | Runners | Dates | Incomplete races |
|---|---:|---:|---:|---:|
| Remington Park | 26 | 205 | 2015-09-27 to 2026-09-28 | 2 |
| Will Rogers Downs | 178 | 1661 | 2020-03-23 to 2020-05-20 | 0 |
| Prairie Meadows | 22 | 175 | 2015-05-25 to 2025-07-06 | 0 |
| Canterbury Park | 0 | 0 | none | 0 |
| Fonner Park | 68 | 523 | 2020-04-27 to 2020-05-28 | 0 |
| Sunland Park | 12 | 88 | 2015-01-24 to 2026-02-15 | 3 |
| Zia Park | 2 | 13 | 2017-11-22 to 2024-11-26 | 0 |
| SunRay Park | 0 | 0 | none | 0 |
| Turf Paradise | 1 | 11 | 2015-02-18 to 2015-02-18 | 0 |
| Turfway Park | 26 | 279 | 2015-02-28 to 2026-03-21 | 6 |
| Charles Town | 26 | 231 | 2015-04-18 to 2026-08-29 | 0 |
| Mountaineer | 19 | 151 | 2015-04-05 to 2026-08-09 | 0 |
| Penn National | 13 | 95 | 2015-05-30 to 2025-06-28 | 0 |
| Mahoning Valley | 2 | 19 | 2017-11-20 to 2019-12-28 | 0 |
| Thistledown | 10 | 82 | 2015-06-20 to 2025-06-21 | 0 |
| Belterra Park | 6 | 47 | 2018-09-03 to 2020-09-10 | 0 |
| Emerald Downs | 7 | 71 | 2015-08-17 to 2021-08-16 | 0 |
| Fair Grounds | 123 | 1055 | 2015-01-17 to 2026-03-21 | 11 |
| Delaware Park | 50 | 375 | 2015-06-20 to 2026-10-03 | 0 |
| Colonial Downs | 22 | 174 | 2019-09-01 to 2026-09-07 | 2 |
| Horseshoe Indianapolis | 40 | 336 | 2015-07-19 to 2025-07-05 | 0 |
| Oaklawn Park | 170 | 1483 | 2015-01-15 to 2026-04-19 | 13 |

No free, authorised source has the full programme of these tracks. That needs an Equibase feed or export: see the source register.

## How full each field is

Share of runners with a value, in races with complete fields.

| Field | All | world_results | pmu_history | kra | ohenery | triple_crown |
|---|---:|---:|---:|---:|---:|---:|
| Surface | 100% | 100% | 99% | 100% | 100% | 100% |
| Distance | 100% | 100% | 100% | 100% | 100% | 100% |
| Going | 71% | 100% | 40% | 36% | 0% | 100% |
| Race class | 70% | 77% | 58% | 100% | 0% | 100% |
| Prize money | 88% | 82% | 100% | 100% | 0% | 100% |
| Start position | 65% | 71% | 46% | 100% | 100% | 0% |
| Jockey or driver | 98% | 100% | 100% | 100% | 0% | 100% |
| Trainer | 98% | 100% | 100% | 100% | 0% | 100% |
| Owner | 98% | 100% | 100% | 100% | 0% | 0% |
| Weight carried | 78% | 100% | 38% | 100% | 98% | 0% |
| Body weight | 7% | 0% | 0% | 100% | 0% | 0% |
| Official rating | 51% | 66% | 26% | 73% | 0% | 0% |
| Age | 100% | 100% | 100% | 100% | 100% | 100% |
| Sex | 100% | 100% | 100% | 100% | 100% | 0% |
| Sire | 91% | 100% | 100% | 0% | 0% | 0% |
| Finishing position or reason | 99% | 100% | 99% | 100% | 37% | 100% |
| Finishing time | 76% | 95% | 46% | 100% | 0% | 8% |
| Sectional times | 7% | 0% | 0% | 100% | 0% | 0% |
| Final price | 97% | 99% | 99% | 99% | 0% | 100% |
| Price before the race | 31% | 0% | 86% | 0% | 0% | 0% |
| Morning line | 2% | 0% | 0% | 0% | 99% | 100% |
| **Average** | **73%** | 76% | 68% | 81% | 35% | 53% |

## Open quality issues

| Severity | Check | Source | Affected | Detail |
|---|---|---|---|---|
| critical | corrupt runner rows | ohenery | 11 | Races [1029, 3122] contain runners with no name or post time. The whole race is excluded, because a partial field gives wrong probabilities. |
| critical | no upcoming races | platform | 0 | No race has a post time in the future. Connect a licensed card feed, or use replay mode. |
| warning | implausible final book | world_results | 456 | Final prices whose implied chances sum outside 95% to 180%. Some prices are missing or wrong. Example race: 2015-01-06/Maronas (URU)/10:45/617272. |
| warning | implausible morning line book | ohenery | 415 | Morning lines whose implied probabilities sum outside 100% to 160%. Often a late scratch. Example race: 1025. |
| warning | incomplete fields | regional_index | 125 | Only the first few finishers are listed. Shown as history; never used for models or backtests. |
| warning | post time assumed | regional_index | 125 | The file has no post times. Only the date is real. |
| warning | same race from two sources | regional_index + world_results | 88 | The same race seems to come from two sources. Model one source at a time, or it counts twice. Example race: 2024-01-20-FAIR-GROUNDS-LECOMTE. |
| warning | duplicate post position | world_results | 57 | Races where two runners share a post position. Example race: 2015-01-08/Meydan (UAE)/6:15/617182. |
| warning | implausible final book | pmu_history | 36 | Final prices whose implied chances sum outside 95% to 180%. Some prices are missing or wrong. Example race: 2022-01-29_R7_C1. |
| warning | rating dates estimated | triple_crown | 30 | The ratings have no publication dates. Those marked after the race count as public a week later. |
| warning | field not verified | world_results | 28 | The runners listed do not match the official number of starters or the finishing order. Kept out of models and backtests. Example race: 778462. |
| warning | result missing | pmu_history | 24 | Past races whose result never arrived. Excluded from modelling. Example race: 2023-01-22_R7_C1. |
| warning | post time assumed | triple_crown | 9 | The file has no post times. 23:00 UTC is assumed for every race. |
| warning | missing morning line | ohenery | 5 | Races where some runners have a morning line and at least one does not. Example race: 157. |
| warning | sentinel post position | ohenery | 4 | Post position 99 treated as missing. |
| warning | same race from two sources | triple_crown + world_results | 3 | The same race seems to come from two sources. Model one source at a time, or it counts twice. Example race: 2024-BS. |
| warning | result missing | kra | 2 | Past races whose result never arrived. Excluded from modelling. Example race: 2-20251213-06. |
| warning | field not verified | kra_copy | 2 | The runners listed do not match the official number of starters or the finishing order. Kept out of models and backtests. Example race: 2-20230113-06. |
| warning | implausible morning line book | triple_crown | 1 | Morning lines whose implied probabilities sum outside 100% to 160%. Often a late scratch. Example race: 2024-PS. |
| warning | same race from two sources | pmu_history + regional_index | 1 | The same race seems to come from two sources. Model one source at a time, or it counts twice. Example race: 2024-10-06_R1_C2. |
| warning | second hand source | kra_copy | 1 | Korean races come from an unofficial copy of KRA data. Run `fp kra-backfill` with a key to replace them. |
| warning | rating source unclear | triple_crown | 1 | The 2024 Derby race-class level (200) links to a preview of Oaklawn Park on 3 February 2024, so it may describe a different race. |
| info | missing weight | pmu_history | 414,713 | Runners with no weight. Treated as average for their race. Example race: 2022-01-01_R1_C1. |
| info | imputed timestamps | world_results | 103,912 | Races whose availability time is an assumption, because the source gave none. Example race: 2015-01-01/Aqueduct (USA)/6:20/616883. |
| info | imputed timestamps | pmu_history | 56,271 | Races whose availability time is an assumption, because the source gave none. Example race: 2022-01-01_R1_C1. |
| info | no jockey or trainer | ohenery | 36,400 | Runners with neither jockey nor trainer. Connections cannot inform predictions. Example race: 1. |
| info | imputed timestamps | kra | 13,172 | Races whose availability time is an assumption, because the source gave none. Example race: 1-20210808-01. |
| info | imputed timestamps | ohenery | 4,484 | Races whose availability time is an assumption, because the source gave none. Example race: 1. |
| info | no jockey or trainer | regional_index | 620 | Runners with neither jockey nor trainer. Connections cannot inform predictions. Example race: 2024-01-01-OAKLAWN-PARK-SMARTY-JONES. |
| info | missing weight | regional_index | 620 | Runners with no weight. Treated as average for their race. Example race: 2024-01-01-OAKLAWN-PARK-SMARTY-JONES. |
| info | missing weight | ohenery | 554 | Runners with no weight. Treated as average for their race. Example race: 1011. |
| info | small win pool | ohenery | 349 | Final win pools under $2,000. A single modest bet would move these prices. Example race: 1005. |
| info | incomplete field | regional_index | 125 | Races without a verified complete field. Kept as history, never used for models or backtests. Example race: 2024-01-01-OAKLAWN-PARK-SMARTY-JONES. |
| info | imputed timestamps | regional_index | 125 | Races whose availability time is an assumption, because the source gave none. Example race: 2024-01-01-OAKLAWN-PARK-SMARTY-JONES. |
| info | missing weight | triple_crown | 115 | Runners with no weight. Treated as average for their race. Example race: 2024-BS. |
| info | incomplete field | world_results | 28 | Races without a verified complete field. Kept as history, never used for models or backtests. Example race: 2017-02-12/Gavea (BRZ)/7:45/669090. |
| info | imputed timestamps | triple_crown | 9 | Races whose availability time is an assumption, because the source gave none. Example race: 2024-BS. |
| info | incomplete field | kra | 2 | Races without a verified complete field. Kept as history, never used for models or backtests. Example race: 1-20261129-10. |
| info | field is final | world_results | 1 | Non-runners are not listed. The field shown is the one that ran, which slightly flatters every model. |
| info | timestamps estimated | kra_copy | 1 | Post times are real. Publication times are estimated: cards two days before, results 20 minutes after. |
| info | times missing | pmu_history | 1 | Only trotters have finishing times. Gallop and jumps races have finishing orders but no times per horse, so they get no speed figure. |
| info | times from margins | world_results | 1 | Only the winner's time was measured. The source works out the others from the distances between horses. |
| info | timestamps estimated | pmu_history | 1 | Odds carry real timestamps. Card, scratch and result times are estimated: a day before, an hour before, and 20 minutes after. |

Important: Historical profitability does not establish future profitability. Pari-mutuel takeout and changing odds can materially reduce apparent model performance.
