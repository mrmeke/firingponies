# 8. Loading your own files

Use this for data you hold the rights to, such as an Equibase export.

1. Put the files in one folder and point the platform at it with `FP_CSV_BUNDLE_DIR`.
2. Add `csv_bundle` to `FP_ENABLED_PROVIDERS` and to `FP_ACKNOWLEDGED_PROVIDERS`. The second says you hold the rights.
3. Run:

```bash
fp ingest csv_bundle
```

All times are ISO 8601 with an offset, such as `2026-05-02T18:57:00-04:00`. Leave a cell empty when a value is unknown.
Never fill in a guess.

## `races.csv` (required)

| Column | Needed | Notes |
|---|---|---|
| `race_id`, `track_id`, `track_name` | yes | Your own ids, kept the same between files |
| `race_date`, `post_time` | yes | |
| `known_at` | yes | When the card was published |
| `breed` | yes | `thoroughbred`, `quarter horse`, `standardbred` and so on |
| `discipline` | yes | `thoroughbred`, `quarter_horse`, `harness`, `pony`, `jumps` or `arabian` |
| `coverage` | yes | `complete` when every starter is listed, `top_finishers` when only the first few are, `unverified` when unsure |
| `official_starters` | no | Checked against the runners listed. A race that fails is not used by any model |
| `result_known_at` | for results | Without it the race counts as not run yet |
| `race_number`, `surface`, `distance_yards`, `going`, `race_class`, `class_level`, `purse`, `currency`, `claiming_price`, `restrictions`, `track_country`, `status`, `source_url` | no | |

## `runners.csv` (required)

| Column | Needed | Notes |
|---|---|---|
| `race_id`, `horse_id`, `horse_name`, `known_at` | yes | |
| `program_number`, `post_position`, `age`, `sex`, `weight_lbs`, `medication`, `equipment` | no | |
| `jockey_id`, `jockey_name`, `trainer_id`, `trainer_name`, `owner_id`, `owner_name` | no | A name needs its id |
| `sire`, `dam`, `damsire` | no | |
| `official_rating`, `body_weight_kg`, `body_weight_change_kg` | no | |
| `scratched_at` | no | When the withdrawal was announced |
| `finish_position`, `finish_time_s`, `beaten_lengths`, `dead_heat`, `outcome` | no | `finish_time_s` must be this horse's own time |

## `odds.csv` (optional)

`race_id`, `horse_id`, `captured_at`, `kind`, and `decimal_odds` or `pool_amount` with `pool_type`.

`kind` keeps three different things apart:

- `morning_line`: the track's own estimate
- `indicative`: a price that could still change
- `final`: after betting closed. Never used to choose a bet

## `payouts.csv` (optional)

`race_id`, `pool_type`, `combination`, `return_per_unit`, `known_at`. The return is for a stake of 1, stake included.
