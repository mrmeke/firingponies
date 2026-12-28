"""Write the whole database to CSV, Parquet and one DuckDB file.

The exports carry the same restrictions as their sources. Most of the history must not be passed on, so they go in
the data folder, which git ignores.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
from sqlalchemy.orm import Session

TABLES = (
    "tracks", "meetings", "races", "horses", "people", "entries", "results", "sectionals", "odds_snapshots",
    "pool_snapshots", "pool_totals", "payouts", "entry_changes", "track_variants", "own_ratings", "ratings",
    "reference_results", "news_items", "news_claims", "predictions", "backtests", "data_sources", "data_quality_issues",
    "raw_documents",
)  # fmt: skip

# One row per runner, which is what most people want to open first.
RUNNERS = """
SELECT r.provider, r.external_id AS race_key, r.race_date, r.post_time, t.country, t.name AS track, r.race_number,
       r.discipline, r.breed, r.coverage, r.status, r.surface, r.distance_yards, r.going, r.race_class, r.class_level,
       r.purse, r.first_prize, r.currency, h.id AS horse_id, h.name AS horse, h.sire, h.dam, e.program_number,
       e.post_position, e.age, e.sex, e.weight_lbs, e.official_rating, e.body_weight_kg, e.body_weight_change_kg,
       e.equipment, j.name AS jockey, tr.name AS trainer, o.name AS owner, e.status AS entry_status,
       x.finish_position, x.finish_time_s, x.beaten_lengths, x.dead_heat, x.outcome,
       ml.decimal_odds AS morning_line, ip.decimal_odds AS price_before_race, ip.captured_at AS price_read_at,
       fp.decimal_odds AS final_price, po.return_per_unit AS official_win_dividend
FROM races r JOIN tracks t ON t.id = r.track_id JOIN entries e ON e.race_id = r.id JOIN horses h ON h.id = e.horse_id
LEFT JOIN people j ON j.id = e.jockey_id LEFT JOIN people tr ON tr.id = e.trainer_id
LEFT JOIN people o ON o.id = e.owner_id LEFT JOIN results x ON x.entry_id = e.id
LEFT JOIN LATERAL (SELECT decimal_odds FROM odds_snapshots q WHERE q.entry_id = e.id AND q.kind = 'morning_line'
    ORDER BY captured_at DESC LIMIT 1) ml ON true
LEFT JOIN LATERAL (SELECT decimal_odds, captured_at FROM odds_snapshots q WHERE q.entry_id = e.id
    AND q.kind = 'indicative' AND q.captured_at < r.post_time ORDER BY captured_at DESC LIMIT 1) ip ON true
LEFT JOIN LATERAL (SELECT decimal_odds FROM odds_snapshots q WHERE q.entry_id = e.id AND q.kind = 'final'
    ORDER BY captured_at DESC LIMIT 1) fp ON true
LEFT JOIN payouts po ON po.race_id = r.id AND po.pool_type = 'win' AND po.combination = e.program_number
ORDER BY r.race_date, r.id, e.id
"""


def export(s: Session, folder: Path) -> dict[str, int]:
    """Returns the rows written per table. Each file is replaced only once it is complete."""
    for kind in ("csv", "parquet"):
        (folder / kind).mkdir(parents=True, exist_ok=True)
    database = folder / "racing.duckdb"
    tmp = folder / "racing.tmp"
    tmp.unlink(missing_ok=True)
    cur = s.connection().connection.driver_connection.cursor()
    con, done = duckdb.connect(str(tmp)), {}
    try:
        for name, query in {**{t: f"SELECT * FROM {t} ORDER BY 1" for t in TABLES}, "runners": RUNNERS}.items():
            plain = folder / "csv" / f"{name}.csv.tmp"
            with plain.open("wb") as f, cur.copy(f"COPY ({query}) TO STDOUT (FORMAT csv, HEADER)") as copy:
                for part in copy:
                    f.write(part)
            # A table with no rows gives no hint of its column types, so everything is read as text there.
            con.execute(
                f"CREATE TABLE {name} AS SELECT * FROM read_csv(?, header = true, sample_size = -1, quote = '\"')",
                [str(plain)],
            )
            done[name] = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            con.execute(f"COPY {name} TO '{folder}/csv/{name}.csv.gz' (FORMAT csv, HEADER, COMPRESSION gzip)")
            con.execute(f"COPY {name} TO '{folder}/parquet/{name}.parquet' (FORMAT parquet, COMPRESSION zstd)")
            plain.unlink()
    finally:
        con.close()
    tmp.replace(database)
    return done
