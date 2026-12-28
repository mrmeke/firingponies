"""Bring every rating together.

``performance`` rates each run after it happened. ``prerace`` says what earlier runs implied before each race,
and is the only stage a model may use. History reaches ``prerace`` through ``as_of_totals`` alone, which counts
nothing that was not already public at decision time. Where the history is missing the rating is missing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .asof import as_of_totals
from .pace import pace_figures
from .speed import speed_figures
from .strength import DRIFT_PER_DAY, PRIOR_VAR, strength_ratings

METHOD = "v1"

# Pseudo-runs at an average result, so three wins from three starts is not read as certainty.
SHRINK = {"horse": 5.0, "jockey": 50.0, "trainer": 50.0, "sire": 100.0, "combo": 30.0, "suit": 4.0, "post": 200.0}
RUN_SD = 12.0  # points a horse varies from run to run, used until it has enough runs of its own
RECENT_RUNS = 3
FLOOR = 40.0  # an eased horse can jog home; anything slower than this says no more about its ability
TREND_RUNS = 5


@dataclass
class Ratings:
    performance: pd.DataFrame
    prerace: pd.DataFrame  # values
    prerace_n: pd.DataFrame  # sample size behind each value
    prerace_se: pd.DataFrame  # standard error where one can be worked out


def going_group(going: pd.Series) -> pd.Series:
    """Dry, good or wet. Countries use different words, so only these three are compared."""
    g = going.fillna("").str.lower()
    wet = g.str.contains(r"soft|heavy|yield|sloppy|muddy|wet|slow|humid|saturated|poor|holding|bad")
    good = g.str.contains(r"good")
    dry = g.str.contains(r"fast|firm|dry|standard|hard")
    return pd.Series(np.select([wet, dry, good], ["wet", "dry", "good"], None), index=going.index)


def distance_band(yards: pd.Series) -> pd.Series:
    return pd.cut(yards, [0, 1210, 1540, 1980, 1e9], labels=["sprint", "seven", "mile", "route"]).astype(object)


def _key(*cols: pd.Series) -> pd.Series:
    """One integer per combination. NaN when any part is missing."""
    ok = pd.concat(cols, axis=1).notna().all(axis=1)
    codes = pd.Series(np.nan, index=cols[0].index)
    if ok.any():
        joined = pd.concat([c[ok].astype(str) for c in cols], axis=1).agg("|".join, axis=1)
        codes[ok] = pd.factorize(joined)[0]
    return codes


def _slope(x: pd.Series) -> float:
    y = x.to_numpy()
    t = np.arange(len(y)) - (len(y) - 1) / 2
    return float(t @ y / (t @ t))


def _days(t: pd.Series) -> pd.Series:
    return t.dt.as_unit("ns").astype("int64") / 86_400e9


def compute(df: pd.DataFrame) -> Ratings:
    done = df["has_result"].astype(bool) & ~df["late_scratch"]
    perf = pd.concat([speed_figures(df), pace_figures(df), strength_ratings(df)], axis=1)
    n = df["field_size"]
    perf["impact"] = (df["won"] - 1 / n).where(done)
    known = df["result_known_at"]

    out, count, se = {}, {}, {}

    def put(name, value, size, error=None):
        ok = value.notna() & (size > 0)
        if ok.any():
            out[name], count[name] = value.where(ok), size.where(ok)
            if error is not None:
                se[name] = error.where(ok)

    def record(name, key, shrink):
        """Wins above an average runner's, per start, shrunk towards zero."""
        ev = pd.DataFrame({"k": key, "known": known, "impact": perf["impact"]})[done]
        if ev["k"].notna().any():
            q = pd.DataFrame({"k": key, "at": df["decision_time"]})
            t = as_of_totals(q, ev, "k", "at", "known", ["impact"], [])
            size = t["n"] + shrink
            put(name, t["sum_impact"] / size, t["n"], np.sqrt((1 / n) * (1 - 1 / n) / size))

    horse = df["horse_id"].astype(float)
    record("form", horse, SHRINK["horse"])
    record("jockey", df["jockey_id"], SHRINK["jockey"])
    record("trainer", df["trainer_id"], SHRINK["trainer"])
    record("jockey_trainer", _key(df["jockey_id"], df["trainer_id"]), SHRINK["combo"])
    record("sire", _key(df["sire"]), SHRINK["sire"])
    band, going = distance_band(df["distance_yards"]), going_group(df["going"])
    third = pd.cut((df.groupby("race_id").cumcount()) / n, [-1, 1 / 3, 2 / 3, 1], labels=["in", "mid", "out"])
    drawn = df["post_position"].notna()
    record(
        "post_position",
        _key(df["track_id"], df["surface"], band, third.astype(object).where(drawn)),
        SHRINK["post"],
    )

    _strength(df, perf, done, put)
    fig = perf["figure"]
    if fig.notna().any():
        _speed(df, perf, band, going, put)
    if perf["late"].notna().any() or perf["style"].notna().any():
        _pace(df, perf, put, out)
    if df["official_rating"].notna().any():
        put("official_rating", df["official_rating"], df["official_rating"].notna().astype(float))

    frame = {k: pd.DataFrame(v, index=df.index) for k, v in (("v", out), ("n", count), ("e", se))}
    return Ratings(perf, frame["v"], frame["n"], frame["e"])


def _asof(df, ev, key="horse_id", known="result_known_at", sums=(), last=()):
    return as_of_totals(df, ev, key, "decision_time", known, list(sums), list(last))


def _strength(df, perf, done, put) -> None:
    ev = df.loc[done, ["horse_id", "result_known_at"]].assign(
        strength=perf["strength"], var=perf["strength_var"], when=_days(df["post_time"]), rivals=perf["beat"],
        purse=np.log(df["purse"].where(df["purse"] > 0)), level=df["class_level"],
    )  # fmt: skip
    h = _asof(df, ev, sums=["rivals"], last=["strength", "var", "when", "purse", "level"])
    away = (_days(df["decision_time"]) - h["last_when"]).clip(0, 365)
    error = np.sqrt((h["last_var"] + DRIFT_PER_DAY * away).clip(upper=PRIOR_VAR))
    put("strength", h["last_strength"], h["n"], error)
    put("opposition", h["sum_rivals"] / h["n"].where(h["n"] > 0), h["n"])
    s = h["last_strength"]
    total, rated = s.groupby(df["race_id"]).transform("sum"), s.notna().groupby(df["race_id"]).transform("sum")
    others = rated - s.notna()
    put("field_strength", (total - s.fillna(0)) / others.where(others > 0), others)
    put("purse_change", np.log(df["purse"].where(df["purse"] > 0)) - h["last_purse"], h["n"])
    put("class_change", df["class_level"] - h["last_level"], h["n"])


def _speed(df, perf, band, going, put) -> None:
    fig = perf["figure"].clip(lower=FLOOR)
    ev = pd.DataFrame(
        {
            "horse_id": df["horse_id"], "known": perf["figure_known_at"], "fig": fig, "sq": fig**2,
            "cls": perf["class_adjusted"].clip(lower=FLOOR), "err": perf["std_error"],
            "band": band, "going": going, "surface": df["surface"], "track_id": df["track_id"],
            "weight": df["weight_lbs"],
        }
    ).dropna(subset=["fig"])  # fmt: skip
    ev = ev.sort_values("known", kind="stable")
    g = ev.groupby("horse_id", sort=False)
    ev["peak"] = g["fig"].cummax()
    recent = g["fig"].rolling(RECENT_RUNS, min_periods=1)
    ev["recent"], ev["recent_n"] = recent.mean().droplevel(0), recent.count().droplevel(0)
    ev["trend"] = g["fig"].rolling(TREND_RUNS, min_periods=3).apply(_slope, raw=False).droplevel(0)
    ev["trend_n"] = g["fig"].rolling(TREND_RUNS, min_periods=1).count().droplevel(0)
    ev["mean_before"] = g["fig"].transform(lambda x: x.expanding().mean().shift())
    has_class = ev["cls"].notna().any()

    h = _asof(df, ev, known="known", sums=["fig", "sq"],
              last=["fig", "peak", "recent", "recent_n", "trend", "trend_n", "cls", "err", "weight"])  # fmt: skip
    size = h["n"].where(h["n"] > 0)
    avg = h["sum_fig"] / size
    raw_var = (h["sum_sq"] / size - avg**2).clip(lower=0) * size / (size - 1).where(size > 1)
    sd = np.sqrt((raw_var.fillna(0) * (size - 1) + RUN_SD**2 * 3) / (size + 2))
    put("speed_last", h["last_fig"], h["n"].clip(upper=1), np.hypot(sd, h["last_err"]))
    put("speed_average", avg, h["n"], sd / np.sqrt(size))
    put("speed_recent", h["last_recent"], h["last_recent_n"], sd / np.sqrt(h["last_recent_n"]))
    put("speed_peak", h["last_peak"], h["n"], np.hypot(sd, h["last_err"]))
    put("speed_consistency", sd.where(h["n"] >= 3), h["n"])
    put("speed_trend", h["last_trend"], h["last_trend_n"], sd / np.sqrt(TREND_RUNS * (TREND_RUNS**2 - 1) / 12))
    if has_class:
        put("speed_class_adjusted", h["last_cls"], h["n"].clip(upper=1), np.hypot(sd, h["last_err"]))

    # Suitability: how much better than its own earlier average a horse ran under today's conditions.
    ev["above"] = ev["fig"] - ev["mean_before"]
    for name, ours in (("distance", band), ("surface", df["surface"]), ("going", going), ("track", df["track_id"])):
        column = {"distance": "band", "track": "track_id"}.get(name, name)
        q = _key(df["horse_id"], ours)
        # Codes must agree between runs and today's races, so past runs reuse the query's own codes.
        e = pd.DataFrame({"k": q.reindex(ev.index), "known": ev["known"], "above": ev["above"]})
        e = e[ev[column].notna() & ev["above"].notna()]
        if len(e):
            t = as_of_totals(df.assign(k=q), e, "k", "decision_time", "known", ["above"], [])
            k = t["n"] + SHRINK["suit"]
            put(f"{name}_suitability", t["sum_above"] / k, t["n"], sd / np.sqrt(k))
    _weight(df, ev, h, put)


def _weight(df, ev, h, put) -> None:
    """Expected change in figure from today's weight against last time's.

    One slope is fitted for all horses, day by day from earlier runs only. A horse's own slope would rest on
    a handful of runs and mostly be noise.
    """
    d = ev.dropna(subset=["weight", "fig"]).copy()
    g = d.groupby("horse_id", sort=False)
    d["dw"], d["df"] = g["weight"].diff(), g["fig"].diff()
    d = d.dropna(subset=["dw", "df"])
    if len(d) < 200:
        return
    d["xy"], d["xx"], d["k"] = d["dw"] * d["df"], d["dw"] ** 2, 0
    t = as_of_totals(df.assign(k=0), d, "k", "decision_time", "known", ["xy", "xx"], [])
    slope = (t["sum_xy"] / t["sum_xx"].where(t["sum_xx"] > 0)).where(t["n"] >= 200)
    put("weight_effect", slope * (df["weight_lbs"] - h["last_weight"]), t["n"].where(slope.notna(), 0))


def _pace(df, perf, put, out) -> None:
    cols = ["early", "late", "finish_kick", "style"]
    runs = perf[cols].copy()
    runs[["early", "late"]] = runs[["early", "late"]].clip(lower=FLOOR)
    ev = pd.concat([df[["horse_id", "result_known_at"]], runs], axis=1).dropna(subset=cols, how="all")
    ev = ev.sort_values("result_known_at", kind="stable")
    for c in cols:
        e = ev.dropna(subset=[c]).copy()
        if e.empty:
            continue
        e["sq"] = e[c] ** 2
        h = _asof(df, e, sums=[c, "sq"])
        size = h["n"].where(h["n"] > 0)
        avg = h[f"sum_{c}"] / size
        sd = np.sqrt((h["sum_sq"] / size - avg**2).clip(lower=0) * size / (size - 1).where(size > 1))
        name = {"style": "running_style", "early": "pace_early", "late": "pace_late"}.get(c, c)
        put(name, avg, h["n"], sd / np.sqrt(size))
        if c == "late":
            put("sectional_consistency", sd.where(h["n"] >= 3), h["n"])
    if "running_style" in out:
        style = out["running_style"]
        front = (style < 0.25).astype(float)
        rated = style.notna().groupby(df["race_id"]).transform("sum")
        rivals = front.groupby(df["race_id"]).transform("sum") - front
        pressure = (rivals / (df["field_size"] - 1).clip(lower=1)).where(rated >= df["field_size"] / 2)
        put("pace_pressure", pressure, rated)
        # Positive when a front-runner has little competition for the lead, or a closer has plenty.
        put("pace_suitability", ((style - 0.5) * (pressure - 0.2)).where(style.notna()), rated)
