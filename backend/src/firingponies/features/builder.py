"""Build model inputs from the runner frame.

Two feature sets:
- ``fundamental``: nothing about the current race's market.
- ``prerace``: adds the morning line, and a live price if one was captured before decision time.

Final odds and pools for the race being predicted are never features. ``assert_no_leakage`` enforces it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..ratings.asof import as_of_totals
from ..ratings.engine import SHRINK, Ratings, compute

FORBIDDEN = {
    "win_pool", "place_pool", "show_pool", "official_win_return", "finish_position", "finish_time_s",
    "final_price", "won", "dead_heat", "result_known_at", "has_result", "late_scratch", "final_prob",
}  # fmt: skip

MIN_COVERAGE = 0.01

# Pre-race ratings used as model inputs. See ratings/engine.py for how each is made.
RATING_LABELS = {
    "form": "Horse's past win record",
    "strength": "Strength of rivals beaten",
    "opposition": "Standard of past opposition",
    "purse_change": "Purse against last race",
    "class_change": "Class change",
    "official_rating": "Official handicap rating",
    "speed_last": "Last speed figure",
    "speed_average": "Average speed figure",
    "speed_recent": "Recent speed figures",
    "speed_peak": "Best speed figure",
    "speed_trend": "Speed improving or declining",
    "speed_class_adjusted": "Last class-adjusted figure",
    "distance_suitability": "Record at this distance",
    "surface_suitability": "Record on this surface",
    "going_suitability": "Record on this going",
    "track_suitability": "Record at this track",
    "weight_effect": "Weight change since last race",
    "pace_early": "Early pace",
    "pace_late": "Late pace",
    "finish_kick": "Finishing acceleration",
    "running_style": "Running style",
    "pace_suitability": "Fit with likely pace",
    "jockey": "Jockey's record",
    "trainer": "Trainer's record",
    "jockey_trainer": "Jockey and trainer together",
    "sire": "Sire's progeny record",
    "post_position": "Track's bias by post position",
}

LABELS = {
    "age_rel": "Age against rivals",
    "weight_rel": "Weight carried against rivals",
    "post_rel": "Post position (inside to outside)",
    "post_rel_sq": "Extreme post positions",
    "post_sprint": "Wide post in a sprint",
    "is_female": "Female against rivals",
    "is_entire": "Uncastrated male against rivals",
    "lasix": "Races on Lasix",
    "lasix_first": "First time on Lasix",
    "body_change": "Body-weight change against rivals",
    "body_swing": "Large body-weight swing",
    "h_top3": "Horse's past top-three record",
    "h_market": "Public support in past races",
    "h_starts": "Recent starts on record",
    "h_unraced": "No recorded start",
    "layoff": "Days since last race",
    "last_top3": "Top three last time",
    "dist_change": "Distance change",
    "surface_switch": "Surface switch",
    **RATING_LABELS,
    "ml_logit": "Morning line",
    "live_logit": "Live odds at decision time",
}
MARKET_FEATURES = ["ml_logit", "live_logit"]


@dataclass
class FeatureSet:
    X: pd.DataFrame  # within-race-centred features; missing means average for the race
    context: pd.DataFrame  # race-level values, usable by tree models only
    coverage: dict[str, float]
    dropped: list[str] = field(default_factory=list)
    ratings: Ratings | None = None
    record: pd.Series | None = None  # each horse's shrunk past win rate: the simplest baseline from history

    def columns(self, kind: str) -> list[str]:
        cols = [c for c in LABELS if c in self.X]
        return cols if kind == "prerace" else [c for c in cols if c not in MARKET_FEATURES]


def assert_no_leakage(columns) -> None:
    bad = FORBIDDEN & set(columns)
    if bad:
        raise AssertionError(f"post-race information used as a feature: {sorted(bad)}")


def _race_log_prob(df: pd.DataFrame, odds: str) -> pd.Series:
    """Centred log of implied probability. NaN for a race with any price missing."""
    lp = -np.log(df[odds])
    complete = df[odds].notna().groupby(df["race_id"]).transform("all")
    return lp.where(complete)


def _days(t: pd.Series) -> pd.Series:
    return t.dt.as_unit("ns").astype("int64") / 86_400e9


def build(df: pd.DataFrame) -> FeatureSet:
    race = df["race_id"]
    n = df["field_size"]
    f = pd.DataFrame(index=df.index)

    f["age_rel"] = df["age"].clip(upper=12)
    f["weight_rel"] = df["weight_lbs"]
    rank = df.groupby("race_id")["post_position"].rank(method="first")
    f["post_rel"] = ((rank - 1) / (n - 1).clip(lower=1)) - 0.5
    f["post_rel_sq"] = f["post_rel"] ** 2
    f["post_sprint"] = f["post_rel"] * (df["distance_yards"] < 1540).astype(float)
    sex = df["sex"].fillna("")
    f["is_female"] = sex.isin(["F", "M"]).astype(float).where(sex != "")
    f["is_entire"] = sex.isin(["C", "H"]).astype(float).where(sex != "")
    med = df["medication"].fillna("")
    f["lasix"] = med.str.contains("L").astype(float)
    f["lasix_first"] = med.isin(["L1", "BL1"]).astype(float)

    swing = df["body_weight_change_kg"]
    f["body_change"], f["body_swing"] = swing, (swing.abs() - 8).clip(lower=0)
    _add_history(df, f)
    ratings = compute(df)
    for c in RATING_LABELS:
        if c in ratings.prerace:
            f[c] = ratings.prerace[c]
    f["ml_logit"] = _race_log_prob(df, "ml_odds")
    f["live_logit"] = _race_log_prob(df, "live_odds")
    assert_no_leakage(f.columns)

    f = f.replace([np.inf, -np.inf], np.nan)
    coverage = f.notna().mean().to_dict()
    centred = f - f.groupby(race).transform("mean")
    # A feature that never varies inside a race cannot separate runners.
    varies = centred.abs().gt(1e-12).mean()
    dropped = [c for c in f if coverage[c] < MIN_COVERAGE or varies[c] < MIN_COVERAGE]
    X = centred.drop(columns=dropped).fillna(0.0)

    pre = ratings.prerace
    context = pd.DataFrame(
        {
            "ctx_field_size": n.astype(float),
            "ctx_distance": df["distance_yards"].astype(float),
            "ctx_turf": (df["surface"] == "turf").astype(float),
            "ctx_age_mean": df["age"].groupby(race).transform("mean"),
            "ctx_strength": pre["strength"].groupby(race).transform("mean") if "strength" in pre else np.nan,
            "ctx_pressure": pre["pace_pressure"].groupby(race).transform("mean") if "pace_pressure" in pre else np.nan,
        },
        index=df.index,
    ).dropna(axis=1, how="all")
    form = pre["form"].fillna(0) if "form" in pre else 0.0
    record = (1 / n + form).clip(lower=0.2 / n)
    record = record / record.groupby(race).transform("sum")
    return FeatureSet(X, context, coverage, dropped, ratings, record)


def _add_history(df: pd.DataFrame, f: pd.DataFrame) -> None:
    done = df["has_result"].astype(bool) & ~df["late_scratch"]
    ev = df.loc[done].copy()
    ev["top3"] = ev["finish_position"].le(3).astype(float)
    ev["top3_impact"] = ev["top3"] - (3 / ev["field_size"]).clip(upper=1)
    # The market's view of a past race is public once that race is over.
    pool = ev.groupby("race_id")["win_pool"].transform("sum")
    support = np.log((ev["win_pool"] / pool * ev["field_size"]).where(ev["win_pool"] > 0))
    ev["support"] = support
    ev["when"] = _days(ev["post_time"])
    ev["surface_code"] = ev["surface"].map({"dirt": 0, "turf": 1, "all-weather": 2})

    h = as_of_totals(
        df, ev, "horse_id", "decision_time", "result_known_at",
        sums=["top3_impact", "support"],
        last=["when", "top3", "distance_yards", "surface_code"],
    )  # fmt: skip
    seen = h["n"] > 0
    f["h_top3"] = h["sum_top3_impact"] / (h["n"] + SHRINK["horse"])
    f["h_market"] = (h["sum_support"] / (h["n"] + 1)).where(seen)
    f["h_starts"] = np.log1p(h["n"])
    f["h_unraced"] = (~seen).astype(float)
    f["layoff"] = np.log1p((_days(df["decision_time"]) - h["last_when"]).clip(lower=0))
    f["last_top3"] = h["last_top3"]
    f["dist_change"] = (df["distance_yards"] - h["last_distance_yards"]) / 220
    code = df["surface"].map({"dirt": 0, "turf": 1, "all-weather": 2})
    f["surface_switch"] = (code != h["last_surface_code"]).astype(float).where(seen)
