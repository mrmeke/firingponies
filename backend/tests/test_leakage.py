"""If any of these fail, no backtest from this codebase can be believed."""

import numpy as np
import pandas as pd
import pytest
from synthetic import make

from firingponies.backtest.walkforward import training_rows
from firingponies.features.builder import FORBIDDEN, assert_no_leakage, build
from firingponies.features.frame import prepare
from firingponies.ratings.asof import as_of_totals


def test_history_excludes_events_known_at_or_after_the_query_time():
    t = pd.Timestamp("2020-01-01T12:00Z")
    events = pd.DataFrame(
        {"k": [1, 1, 1], "known": [t, t + pd.Timedelta("1h"), t + pd.Timedelta("2h")], "v": [1.0, 10.0, 100.0]}
    )
    queries = pd.DataFrame({"k": [1, 1, 1, 2], "at": [t, t + pd.Timedelta("1h"), t + pd.Timedelta("3h"), t]})
    r = as_of_totals(queries, events, "k", "at", "known", ["v"], ["v"])
    assert r["n"].tolist() == [0, 1, 3, 0]
    assert r["sum_v"].tolist() == [0, 1, 111, 0]


@pytest.fixture(scope="module")
def frame():
    return make(days=10, races_per_day=24, horses=300)


def test_features_do_not_change_when_the_future_is_removed(frame):
    cut = sorted(frame["race_date"].unique())[6]
    past = frame[frame["race_date"] <= cut]
    a = build(frame).X.loc[past.index]
    b = build(past).X
    cols = [c for c in a.columns if c in b.columns]
    assert {"form", "jockey", "speed_last", "speed_average", "strength", "weight_effect"} <= set(cols)
    pd.testing.assert_frame_equal(a[cols], b[cols])


def test_features_do_not_change_when_future_results_are_scrambled(frame):
    cut = sorted(frame["race_date"].unique())[6]
    changed = frame.copy()
    later = changed["race_date"] >= cut
    rng = np.random.default_rng(0)
    for c in ("finish_position", "win_pool", "finish_time_s"):
        changed.loc[later, c] = rng.permutation(changed.loc[later, c].to_numpy())
    changed["won"] = (changed["finish_position"] == 1).astype(float)
    same_day_or_before = frame["race_date"] < cut
    a, b = build(frame).X[same_day_or_before], build(changed).X[same_day_or_before]
    pd.testing.assert_frame_equal(a, b)


def test_a_races_own_result_never_reaches_its_own_features(frame):
    race = frame.loc[frame["race_date"] == frame["race_date"].max(), "race_id"].iloc[0]
    rows = frame["race_id"] == race
    changed = frame.copy()
    changed.loc[rows, "finish_position"] = changed.loc[rows, "finish_position"].to_numpy()[::-1]
    changed.loc[rows, "win_pool"] = changed.loc[rows, "win_pool"].to_numpy()[::-1]
    changed["won"] = (changed["finish_position"] == 1).astype(float)
    pd.testing.assert_frame_equal(build(frame).X[rows], build(changed).X[rows])


def test_final_market_columns_are_refused_as_features():
    with pytest.raises(AssertionError):
        assert_no_leakage(["age_rel", "win_pool"])
    assert {"win_pool", "finish_position", "official_win_return"} <= FORBIDDEN


def test_training_rows_only_use_results_already_public(frame):
    at = frame["decision_time"].quantile(0.5)
    rows = training_rows(frame, at)
    assert len(rows) and (frame["result_known_at"].iloc[rows] < at).all()


def test_scratches_known_before_and_after_the_decision(frame):
    raw = frame.drop(columns=["decision_time", "late_scratch", "field_size", "won"]).copy()
    race = raw["race_id"].iloc[0]
    idx = raw.index[raw["race_id"] == race]
    post = raw.loc[idx[0], "post_time"]
    raw.loc[idx[0], "scratched_at"] = post - pd.Timedelta("2h")
    raw.loc[idx[1], "scratched_at"] = post - pd.Timedelta("2min")
    out = prepare(raw, 10)
    got = out[out["race_id"] == race]
    assert len(got) == len(idx) - 1
    assert got["late_scratch"].sum() == 1
