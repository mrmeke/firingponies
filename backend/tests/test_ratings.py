"""Ratings: formulas, sample sizes, and refusing to rate where there is nothing to go on."""

import numpy as np
import pandas as pd
import pytest
from synthetic import make

from firingponies.ratings.engine import compute, distance_band, going_group
from firingponies.ratings.pace import summarise_calls
from firingponies.ratings.speed import MIN_PAR_RACES, speed_figures


@pytest.fixture(scope="module")
def world():
    df = make(days=12, races_per_day=24, horses=300, seed=8)
    return df, compute(df)


def test_better_horses_get_better_ratings(world):
    df, r = world
    late = df["race_date"] > sorted(df["race_date"].unique())[7]
    chance = np.log(df["true_p"]) - np.log(df["true_p"]).groupby(df["race_id"]).transform("mean")
    for name in ("speed_average", "strength", "form", "jockey"):
        v = r.prerace.loc[late, name]
        assert v.corr(chance[late]) > 0.15, name


def test_every_rating_has_a_sample_size_and_none_is_made_up(world):
    df, r = world
    assert (r.prerace.notna() == r.prerace_n.gt(0)).all().all()
    first = ~df.duplicated("horse_id")
    for name in ("speed_last", "speed_average", "strength", "form", "speed_peak"):
        assert r.prerace.loc[first, name].isna().all(), name
    # No source fields, so no such ratings: they are absent, not zero.
    assert not {"official_rating", "pace_early", "running_style", "class_change"} & set(r.prerace)


def test_uncertainty_shrinks_with_more_runs(world):
    _, r = world
    n, se = r.prerace_n["speed_average"], r.prerace_se["speed_average"]
    assert se[n == 1].mean() > se[n == 5].mean() > se[n >= 9].mean() > 0


def test_no_speed_figure_until_enough_earlier_races(world):
    df, _ = world
    f = speed_figures(df)
    first_day = df["race_date"] == df["race_date"].min()
    assert f.loc[first_day, "figure"].isna().all() and f.loc[~first_day, "figure"].notna().all()
    few = df[df["race_id"].isin(df["race_id"].unique()[: MIN_PAR_RACES - 1])]
    assert speed_figures(few)["figure"].isna().all()


def test_a_fast_track_does_not_flatter_the_horses_on_it():
    df = make(days=10, races_per_day=24, horses=300, seed=5)
    day = sorted(df["race_date"].unique())[-1]
    fast = df.copy()
    rows = fast["race_date"] == day
    fast.loc[rows, "finish_time_s"] *= 0.98
    a, b = speed_figures(df)[rows], speed_figures(fast)[rows]
    raw = (b["track_adjusted"] - a["track_adjusted"]).mean()
    adjusted = (b["figure"] - a["figure"]).mean()
    assert raw == pytest.approx(500 * 0.0202, abs=0.1)
    assert abs(adjusted) < 0.35 * raw  # most of it is taken as track speed; some is kept as doubt
    assert (b["variant"] > a["variant"]).all()


def test_an_eased_horse_does_not_wreck_its_average():
    df = make(days=10, races_per_day=24, horses=200, seed=5)
    base = compute(df).prerace["speed_average"]
    row = df.index[(df["race_date"] == sorted(df["race_date"].unique())[4]) & (df["finish_position"] > 4)][0]
    df.loc[row, "finish_time_s"] = 200.0
    after = df.index[(df["horse_id"] == df.loc[row, "horse_id"]) & (df.index > row)]
    drop = (base - compute(df).prerace["speed_average"])[after].max()
    assert 0 < drop < 62


def calls(**rows):
    return pd.DataFrame(rows)


def test_pace_uses_each_runners_own_times_only():
    runners = pd.DataFrame({"distance_yards": [1312.3, 1312.3], "finish_time_s": [74.0, 75.0]}, index=[1, 2])
    c = calls(
        entry_id=[1, 1, 2],
        distance_yards=[218.7, 656.2, 656.2],
        elapsed_s=[13.5, 36.5, None],  # runner 2 has a position but no time of its own
        position=[1, 1, 2],
    )
    out = summarise_calls(c, runners)
    assert out.loc[1, "v_early"] == pytest.approx(200 / 13.5, rel=0.01)
    assert out.loc[1, "v_late"] == pytest.approx(600 / (74.0 - 36.5), rel=0.01)
    assert out.loc[2].isna().all()


def test_impossible_speeds_are_discarded():
    runners = pd.DataFrame({"distance_yards": [1312.3], "finish_time_s": [74.0]}, index=[1])
    c = calls(entry_id=[1], distance_yards=[218.7], elapsed_s=[5.0], position=[1])
    assert summarise_calls(c, runners)["v_early"].isna().all()


def test_words_for_going_are_grouped_across_countries():
    g = going_group(pd.Series(["Fast", "sloppy", "saturated (18%)", "dry (3%)", "Good", None, "Good to Soft"]))
    assert g.fillna("unknown").tolist() == ["dry", "wet", "wet", "dry", "good", "unknown", "wet"]
    assert distance_band(pd.Series([1100, 1320, 1760, 2200])).tolist() == ["sprint", "seven", "mile", "route"]
