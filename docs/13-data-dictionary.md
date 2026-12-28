# 13. Data dictionary

Written by `fp dictionary` from the database schema. The CSV, Parquet and DuckDB exports use the same tables.

Start with `runners`, which exists only in the exports: one row per horse per race with everything joined.

An empty value means the source did not give it. Nothing is filled in.

## tracks

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `provider` | text | no | Which source the row came from. See the source register |
| `external_id` | text | no | The source's own identifier, or one built from the date, course and time |
| `name` | text | no | Name as the source writes it |
| `country` | text | yes | Three-letter country code |
| `latitude` | number | yes | Degrees north |
| `longitude` | number | yes | Degrees east |
| `timezone` | text | yes | Local time zone |
| `anonymised` | boolean | no | The source hides the real name |

## meetings

One day's racing at one track.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `track_id` | whole number | no | The track |
| `meeting_date` | date | no | Local date of the meeting |
| `weather` | text | yes | Weather as the source describes it |

## races

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `provider` | text | no | Which source the row came from. See the source register |
| `external_id` | text | no | The source's own identifier, or one built from the date, course and time |
| `track_id` | whole number | no | The track |
| `meeting_id` | whole number | yes | The meeting: one track on one day |
| `race_date` | date | no | Local date of the race |
| `race_number` | whole number | yes | Number on the card |
| `post_time` | time | no | Scheduled start, stored in UTC |
| `timezone_uncertain` | boolean | no | The source does not make the hour certain, so results count as known only the next day |
| `actual_start` | time | yes | When the race really started, where given |
| `breed` | text | no | thoroughbred, trotter, pony, arabian or as the source says |
| `discipline` | choice | no | thoroughbred (flat), quarter_horse, harness, pony, jumps, arabian or other. Never mixed in a model |
| `coverage` | choice | no | complete: every starter is stored. top_finishers: only the first few. unverified: cannot be proved |
| `official_starters` | whole number | yes | Number that ran, as the source states it. Used to prove a field is complete |
| `surface` | text | yes | turf, dirt or all-weather |
| `distance_yards` | whole number | yes | Race distance in yards. One metre is 1.0936 yards |
| `going` | text | yes | Track condition in the source's words, put into English |
| `race_class` | text | yes | Class or condition of the race |
| `class_level` | number | yes | Class as a number, higher is better. Comparable only within one source |
| `purse` | number | yes | Total prize money, in the stated currency |
| `first_prize` | number | yes | Winner's prize, in the stated currency |
| `currency` | text | yes | Currency of the amounts |
| `claiming_price` | number | yes | Lowest price at which a runner could be claimed |
| `restrictions` | text | yes | Who may run: age, sex, rating band and so on |
| `pool_reach` | text | yes | Where bets on the race are taken: national, regional or local. Local pools can be tiny |
| `source_url` | text | yes | Where the row can be checked |
| `status` | choice | no | scheduled, official or cancelled |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |
| `known_at_imputed` | boolean | no | True when that time is our estimate, because the source gives none |

## horses

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `provider` | text | no | Which source the row came from. See the source register |
| `external_id` | text | no | The source's own identifier, or one built from the date, course and time |
| `name` | text | no | Name as the source writes it |
| `sire` | text | yes | Father |
| `dam` | text | yes | Mother |
| `damsire` | text | yes | Mother's father |
| `birth_year` | whole number | yes | Year of birth |

## people

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `provider` | text | no | Which source the row came from. See the source register |
| `role` | text | no | jockey, trainer or owner. Trotting drivers count as jockeys |
| `external_id` | text | no | The source's own identifier, or one built from the date, course and time |
| `name` | text | no | Name as the source writes it |

## entries

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `race_id` | whole number | no | The race |
| `horse_id` | whole number | no | The horse |
| `jockey_id` | whole number | yes | Rider or driver |
| `trainer_id` | whole number | yes | Trainer |
| `program_number` | text | yes | Number worn, as text because some are like 1A |
| `post_position` | whole number | yes | Start position. In French trotting it is often absent |
| `age` | whole number | yes | Age in years on the day |
| `sex` | text | yes | Source's letter: G gelding, F filly, M mare, C colt, H horse, R ridgling. Some sources use F and C for any age |
| `weight_lbs` | number | yes | Weight carried, in pounds |
| `official_rating` | number | yes | The racing authority's own rating. Not comparable between countries |
| `body_weight_kg` | number | yes | The horse's own weight on the day |
| `body_weight_change_kg` | number | yes | Change in that weight since the last race |
| `owner_id` | whole number | yes | Owner |
| `own_distance_yards` | whole number | yes | Set only when this runner started from a different mark, as in trotting |
| `medication` | text | yes | Declared medication |
| `equipment` | text | yes | Declared equipment |
| `status` | choice | no | entered or scratched |
| `scratched_at` | time | yes | When it was withdrawn. Empty if it ran |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |
| `known_at_imputed` | boolean | no | True when that time is our estimate, because the source gives none |

## results

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `entry_id` | whole number | no | One horse in one race |
| `finish_position` | whole number | yes | Official position. Empty if it did not finish: see outcome |
| `finish_time_s` | number | yes | This runner's own time in seconds. Never copied from the winner |
| `beaten_lengths` | number | yes | Lengths behind the winner |
| `dead_heat` | boolean | no | Shared the position |
| `outcome` | text | yes | Why there is no position: fell, pulled_up, broke_gait, disqualified and so on |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |
| `known_at_imputed` | boolean | no | True when that time is our estimate, because the source gives none |

## sectionals

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `entry_id` | whole number | no | One horse in one race |
| `call_index` | whole number | no | Order of the timing point |
| `distance_yards` | number | yes | Distance run at this point, from the start |
| `elapsed_s` | number | yes | Seconds from the start to this point |
| `position` | whole number | yes | Place in the field at this point |

## odds_snapshots

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `entry_id` | whole number | no | One horse in one race |
| `provider` | text | no | Which source the row came from. See the source register |
| `kind` | choice | no | morning_line: forecast. indicative: real price before the race. final: price at the off or paid |
| `decimal_odds` | number | no | Total return for a stake of 1. A price of 4.0 is 3 to 1 |
| `captured_at` | time | no | When the price or pool was read |
| `captured_at_imputed` | boolean | no | True when that time is our estimate |

## pool_snapshots

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `entry_id` | whole number | no | One horse in one race |
| `provider` | text | no | Which source the row came from. See the source register |
| `pool_type` | choice | no | win, place, show, quinella, exacta, trio, trifecta. Place means the first two in the US and usually three elsewhere |
| `amount` | number | no | Money in the pool |
| `is_final` | boolean | no | True for the pool after betting closed |
| `captured_at` | time | no | When the price or pool was read |

## pool_totals

Money in a race's pools, when the source gives totals but not each runner's share.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `race_id` | whole number | no | The race |
| `provider` | text | no | Which source the row came from. See the source register |
| `pool_name` | text | no | Name of the pool |
| `amount` | number | no | Money in the pool |
| `currency` | text | yes | Currency of the amounts |
| `is_final` | boolean | no | True for the pool after betting closed |
| `captured_at` | time | no | When the price or pool was read |

## payouts

Declared dividends. Never write a derived figure here.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `race_id` | whole number | no | The race |
| `pool_type` | choice | no | win, place, show, quinella, exacta, trio, trifecta. Place means the first two in the US and usually three elsewhere |
| `combination` | text | no | Winning number or numbers. Ordered pools keep finishing order |
| `return_per_unit` | number | no | Official payout for a stake of 1, stake included |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |

## entry_changes

Append-only history of scratches, rider, equipment, medication and surface changes.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `race_id` | whole number | no | The race |
| `entry_id` | whole number | yes | One horse in one race |
| `field` | text | no | What changed |
| `old_value` | text | yes | Value before |
| `new_value` | text | yes | Value after |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |
| `source` | text | no | Where it came from |
| `source_url` | text | yes | Where the row can be checked |

## track_variants

How fast or slow a surface ran on one day, estimated from that day's results.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `track_id` | whole number | no | The track |
| `race_date` | date | no | Local date of the race |
| `surface` | text | no | turf, dirt or all-weather |
| `discipline` | choice | no | thoroughbred (flat), quarter_horse, harness, pony, jumps, arabian or other. Never mixed in a model |
| `value` | number | no | Points faster (positive) or slower than normal that day |
| `std_error` | number | no | Uncertainty of the value, one standard error |
| `races` | whole number | no | Races behind the estimate |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |
| `method` | text | no | Version of the formula. See docs/09-ratings.md |

## own_ratings

Our own ratings. See docs/09-ratings.md for each formula.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `entry_id` | whole number | no | One horse in one race |
| `stage` | text | no | performance: after the run. prerace: what earlier runs implied. Only prerace may forecast |
| `metric` | text | no | Which rating |
| `value` | number | no | The rating |
| `std_error` | number | yes | Uncertainty of the value, one standard error |
| `sample_size` | whole number | no | Number of runs behind it. Never zero |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |
| `method` | text | no | Version of the formula. See docs/09-ratings.md |

## ratings

Third-party ratings, for display only. Nothing in features/ or ml/ may read this table.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `race_id` | whole number | no | The race |
| `entry_id` | whole number | yes | One horse in one race |
| `source` | text | no | Where it came from |
| `metric` | text | no | Which rating |
| `value` | number | no | The rating |
| `published_before_race` | boolean | no | Whether the published rating existed before the race |
| `known_at` | time | no | When this fact became public. Nothing is used in a forecast before this time |
| `known_at_imputed` | boolean | no | True when that time is our estimate, because the source gives none |
| `source_url` | text | yes | Where the row can be checked |
| `notes` | text | yes | Remarks from the source |

## reference_results

Results too incomplete to be a race: winner only, with no date. Never used in modelling.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `provider` | text | no | Which source the row came from. See the source register |
| `external_id` | text | no | The source's own identifier, or one built from the date, course and time |
| `race_name` | text | no | Name of the race |
| `race_year` | whole number | no | Year only, because the source gives no date |
| `track_name` | text | no | Track |
| `country` | text | yes | Three-letter country code |
| `surface` | text | yes | turf, dirt or all-weather |
| `distance_yards` | whole number | yes | Race distance in yards. One metre is 1.0936 yards |
| `race_class` | text | yes | Class or condition of the race |
| `horse_name` | text | no | Horse |
| `jockey` | text | yes | Jockey |
| `trainer` | text | yes | Trainer |
| `finish_position` | whole number | no | Official position. Empty if it did not finish: see outcome |
| `finish_time_s` | number | yes | This runner's own time in seconds. Never copied from the winner |
| `source_url` | text | yes | Where the row can be checked |

## news_items

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `url` | text | no | Address |
| `source` | text | no | Where it came from |
| `source_is_official` | boolean | no | Comes from a racing authority or track |
| `title` | text | no | Headline |
| `summary` | text | yes | Short summary. Articles are never stored |
| `published_at` | time | yes | When the source published it |
| `fetched_at` | time | no | When we read it |

## news_claims

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `news_item_id` | whole number | no | The news item |
| `category` | text | no | injury, jockey_change, scratch and so on |
| `subject` | text | yes | Who or what the claim is about |
| `horse_id` | whole number | yes | The horse |
| `polarity` | whole number | no | 1 says it is so, -1 denies it |
| `verification` | choice | no | official, reported or rumor |
| `evidence` | text | no | The words the claim rests on |
| `conflicts_with` | json | no | Other claims that say the opposite |

## predictions

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `model_run_id` | whole number | no | The model that made the forecast |
| `entry_id` | whole number | no | One horse in one race |
| `as_of` | time | no | Moment the forecast was made |
| `p_win` | number | no | Estimated chance of winning. Adds to 1 in each race |
| `p_win_low` | number | yes | Lower end of the 90% range |
| `p_win_high` | number | yes | Upper end of the 90% range |
| `p_place` | number | yes | Estimated chance of the first two |
| `p_show` | number | yes | Estimated chance of the first three |
| `components` | json | no | What each model said |
| `factors` | json | no | What moved the forecast most |

## backtests

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `name` | text | no | Name as the source writes it |
| `created_at` | time | no | When it was run |
| `dataset_fingerprint` | text | no | Hash of the exact data used |
| `config` | json | no | Settings of the test |
| `model_metrics` | json | no | Accuracy measures |
| `strategies` | json | no | Simulated betting results |
| `warnings` | json | no | What to keep in mind when reading it |

## data_sources

The source and licensing register.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `key` | text | no | Short name of the source |
| `name` | text | no | Name as the source writes it |
| `url` | text | yes | Address |
| `licence` | text | no | What the source allows |
| `coverage` | text | yes | Places the source covers |
| `disciplines` | text | yes | Kinds of racing |
| `dates` | text | yes | Period available |
| `fields` | text | yes | What it contains |
| `update_frequency` | text | yes | How often it changes |
| `cost` | text | yes | Price |
| `restrictions` | text | yes | Limits on access or use |
| `reliability` | whole number | yes | 1 poor to 5 the racing authority itself |
| `reliability_reason` | text | yes | Why |
| `status` | text | no | loaded, ready, needs_key, needs_export, not_loaded or rejected |
| `status_detail` | text | yes | What is left to do |
| `authorisation` | text | yes | Who says the data may be used |

## data_quality_issues

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `detected_at` | time | no | When the problem was first seen |
| `provider` | text | no | Which source the row came from. See the source register |
| `check_name` | text | no | Which check failed |
| `severity` | text | no | critical, warning or info |
| `race_id` | whole number | yes | The race |
| `affected` | whole number | no | Number of rows or races |
| `detail` | text | no | Explanation |
| `resolved_at` | time | yes | When it stopped |

## raw_documents

What a source sent, exactly. The bytes sit in the raw store under their hash; rows cannot be changed.

| Column | Type | Can be empty | Meaning |
|---|---|---|---|
| `id` | whole number | no | Row number inside this database |
| `provider` | text | no | Which source the row came from. See the source register |
| `location` | text | no | Where the file came from |
| `sha256` | text | no | Hash of the exact file |
| `bytes` | whole number | no | Size |
| `stored_as` | text | yes | Path inside the data folder |
| `fetched_at` | time | no | When we read it |
