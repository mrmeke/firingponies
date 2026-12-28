"""The one join allowed to bring history into a prediction.

``as_of_totals`` attaches to each query the running totals of an entity's past events, counting only
events whose ``known_at`` is strictly earlier than the query's time. Every history feature goes through
it, so there is one place to get leakage right, and one place to test.
"""

from __future__ import annotations

import pandas as pd


def as_of_totals(
    queries: pd.DataFrame, events: pd.DataFrame, key: str, at: str, known: str, sums: list[str], last: list[str]
) -> pd.DataFrame:
    """Return a frame aligned to ``queries.index`` with ``n``, ``sum_*`` and ``last_*`` columns."""
    ev = events.dropna(subset=[key, known]).sort_values(known, kind="stable")
    out = pd.DataFrame({key: ev[key].astype("int64"), known: ev[known]})
    g = ev.groupby(key, sort=False)
    out["n"] = g.cumcount() + 1
    for c in sums:
        out[f"sum_{c}"] = ev[c].fillna(0.0).groupby(ev[key], sort=False).cumsum()
    for c in last:
        out[f"last_{c}"] = ev[c]

    q = queries[[key, at]].dropna(subset=[key]).copy()
    q[key] = q[key].astype("int64")
    q["_row"] = q.index
    q = q.sort_values(at, kind="stable")
    joined = pd.merge_asof(q, out, left_on=at, right_on=known, by=key, allow_exact_matches=False)
    cols = ["n", *(f"sum_{c}" for c in sums), *(f"last_{c}" for c in last)]
    joined = joined.set_index("_row")[cols].reindex(queries.index)
    joined["n"] = joined["n"].fillna(0)
    for c in sums:
        joined[f"sum_{c}"] = joined[f"sum_{c}"].fillna(0.0)
    return joined
