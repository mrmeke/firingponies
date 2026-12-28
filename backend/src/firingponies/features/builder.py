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

from .asof import as_of_totals
from .speed import speed_figures

FORBIDDEN = {
    "win_pool", "place_pool", "show_pool", "official_win_return", "finish_position", "finish_time_s",
    "final_price", "won", "dead_heat", "result_known_at", "has_result", "late_scratch", "final_prob",
}  # fmt: skip

# Pseudo-starts at an average result, so three wins from three starts is not read as certainty.
SHRINK = {"horse": 5.0, "jockey": 50.0, "trainer": 50.0, "sire": 100.0}
MIN_COVERAGE = 0.01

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
    "h_impact": "Horse's past win record",
    "h_top3": "Horse's past top-three record",
    "h_market": "Public support in past races",
    "h_starts": "Recent starts on record",
    "h_unraced": "No recorded start",
    "layoff": "Days since last race",
    "last_top3": "Top three last time",
    "dist_change": "Distance change",
    "surface_switch": "Surface switch",
    "class_change": "Class change",
    "fig_last": "Last speed figure",
    "fig_avg": "Average speed figure",
    "jockey_impact": "Jockey's record",
    "trainer_impact": "Trainer's record",
    "sire_impact": "Sire's progeny record",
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

    _add_history(df, f)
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

    context = pd.DataFrame(
        {
            "ctx_field_size": n.astype(float),
            "ctx_distance": df["distance_yards"].astype(float),
            "ctx_turf": (df["surface"] == "turf").astype(float),
            "ctx_age_mean": df["age"].groupby(race).transform("mean"),
        },
        index=df.index,
    )
    return FeatureSet(X=X, context=context, coverage=coverage, dropped=dropped)


def _add_history(df: pd.DataFrame, f: pd.DataFrame) -> None:
    done = df["has_result"].astype(bool) & ~df["late_scratch"]
    ev = df.loc[done].copy()
    ev["impact"] = ev["won"] - 1 / ev["field_size"]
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
        sums=["impact", "top3_impact", "support"],
        last=["when", "top3", "distance_yards", "surface_code", "class_level"],
    )  # fmt: skip
    k = SHRINK["horse"]
    seen = h["n"] > 0
    f["h_impact"] = h["sum_impact"] / (h["n"] + k)
    f["h_top3"] = h["sum_top3_impact"] / (h["n"] + k)
    f["h_market"] = (h["sum_support"] / (h["n"] + 1)).where(seen)
    f["h_starts"] = np.log1p(h["n"])
    f["h_unraced"] = (~seen).astype(float)
    f["layoff"] = np.log1p((_days(df["decision_time"]) - h["last_when"]).clip(lower=0))
    f["last_top3"] = h["last_top3"]
    f["dist_change"] = (df["distance_yards"] - h["last_distance_yards"]) / 220
    code = df["surface"].map({"dirt": 0, "turf": 1, "all-weather": 2})
    f["surface_switch"] = (code != h["last_surface_code"]).astype(float).where(seen)
    f["class_change"] = df["class_level"].astype(float) - h["last_class_level"].astype(float)

    figs = speed_figures(df)
    if figs["figure"].notna().any():
        fe = pd.concat([df[["horse_id"]], figs], axis=1).dropna(subset=["figure"])
        g = as_of_totals(df, fe, "horse_id", "decision_time", "figure_known_at", ["figure"], ["figure"])
        f["fig_last"] = g["last_figure"]
        f["fig_avg"] = (g["sum_figure"] / g["n"]).where(g["n"] > 0)

    df = df.assign(sire_id=pd.factorize(df["sire"])[0])
    df["sire_id"] = df["sire_id"].where(df["sire_id"] >= 0)
    ev["sire_id"] = df.loc[ev.index, "sire_id"]
    for key, name in (("jockey_id", "jockey"), ("trainer_id", "trainer"), ("sire_id", "sire")):
        if ev[key].notna().any():
            t = as_of_totals(df, ev, key, "decision_time", "result_known_at", ["impact"], [])
            f[f"{name}_impact"] = t["sum_impact"] / (t["n"] + SHRINK[name])
