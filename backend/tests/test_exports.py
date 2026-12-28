"""Exports, stored ratings and the coverage report."""

from datetime import timedelta

import duckdb
import pandas as pd
import pytest
from conftest import NAMES, POST, make_race
from sqlalchemy import select

from firingponies.dictionary import MEANING
from firingponies.dictionary import render as dictionary
from firingponies.exports import TABLES, export
from firingponies.ingest.coverage import fields, render, summary
from firingponies.ingest.quality import run_checks
from firingponies.orm import Base, Coverage, DataQualityIssue, OwnRating, TrackVariant
from firingponies.ratings import store

ORDER = [1, 2, 3, 4, 5, 6, 7, 8]


def season(days=12, races=3):
    out = []
    for d in range(days):
        for k in range(races):
            post = POST - timedelta(days=30 - d, hours=-k)
            finish = ORDER[(d + k) % 3 :] + ORDER[: (d + k) % 3]
            times = {n: {"finish_time_s": 72 + p * 0.2 + d % 2} for n, p in zip(NAMES, finish, strict=True)}
            out.append(make_race(f"d{d}r{k}", post, finish, **times))
    return out


def test_exports_agree_with_the_database_in_every_format(s, load, tmp_path):
    load(make_race(finish=ORDER, payouts=[("win", "1", 3.4)]))
    done = export(s, tmp_path)
    assert set(done) == {*TABLES, "runners"} and done["runners"] == done["entries"] == 8 and done["races"] == 1
    con = duckdb.connect(str(tmp_path / "racing.duckdb"), read_only=True)
    row = "SELECT horse, finish_position, morning_line, official_win_dividend FROM {} WHERE finish_position = 1"
    expected = [("Alpha", 1, 3.0, 3.4)]
    assert con.execute(row.format("runners")).fetchall() == expected
    assert con.execute(row.format(f"'{tmp_path}/parquet/runners.parquet'")).fetchall() == expected
    assert con.execute(row.format(f"'{tmp_path}/csv/runners.csv.gz'")).fetchall() == expected
    assert not list(tmp_path.rglob("*.tmp"))


def test_ratings_are_stored_with_sample_sizes_and_kept_apart_by_stage(s, load, tmp_path, monkeypatch):
    load(*season())
    monkeypatch.setattr(store, "MIN_RACES", 10)
    todo = store.groups(s)
    assert todo == [("test", "thoroughbred", "thoroughbred")]
    first = store.rate(s, *todo[0], tmp_path)
    again = store.rate(s, *todo[0], tmp_path)
    rows = s.scalars(select(OwnRating)).all()
    assert first["stored"] == again["stored"] == len(rows) > 0
    assert {r.stage for r in rows} == {"performance", "prerace"} and all(r.sample_size > 0 for r in rows)
    assert first["variants"] == len(s.scalars(select(TrackVariant)).all()) > 0
    whole = pd.read_parquet(next(tmp_path.glob("*.parquet")))
    assert len(whole) == 36 * 8
    # A rating's sample size sits beside it, and there is none without earlier runs.
    assert (whole["pre_strength"].notna() == whole["n_strength"].gt(0)).all()
    assert whole.loc[whole["race_date"] == whole["race_date"].min(), "pre_speed_average"].isna().all()


def test_coverage_counts_only_complete_official_fields(s, load):
    part = make_race("R2", POST + timedelta(hours=1), [1, 2, 3, None, None, None, None, None])
    part.coverage = Coverage.TOP_FINISHERS
    load(make_race(finish=ORDER), part, make_race("R3", POST + timedelta(hours=2)))
    m = summary(s)
    assert (m["races"], m["runners"], m["incomplete"], m["duplicates"]) == (1, 8, 1, 0)
    (f,) = fields(s)
    assert f["Morning line"] == 1 and f["Finishing time"] == 0 and f["Jockey or driver"] == 1
    page = render(s)
    assert "| Remington Park | 0 |" in page and "| Finland | 0 |" in page
    assert "Historical profitability does not establish future profitability" in page


@pytest.mark.parametrize("days,expected", [(-10, 1), (0, 0)])
def test_a_past_race_without_a_result_is_reported(s, load, days, expected):
    load(make_race(post=POST + timedelta(days=days - 5 * 365)) if days else make_race())
    run_checks(s)
    found = s.scalars(select(DataQualityIssue).where(DataQualityIssue.check_name == "result_missing")).all()
    assert len(found) == expected


def test_every_exported_column_has_a_meaning_and_no_meaning_is_left_over():
    page = dictionary()  # raises if a column has none
    used = {c.name for t in TABLES for c in Base.metadata.tables[t].columns}
    assert {k.split(".")[-1] for k in MEANING} == used
    assert all(f"## {t}" in page for t in TABLES)
