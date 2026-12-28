"""Track how a model's forecasts hold up as results arrive."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

_SQL = """
SELECT r.race_date, r.id, p.p_win,
       coalesce(p.components->>'early_price', p.components->>'morning_line')::float AS early, x.finish_position
FROM predictions p JOIN entries e ON e.id = p.entry_id JOIN races r ON r.id = e.race_id
JOIN results x ON x.entry_id = e.id
WHERE p.model_run_id = :run AND x.known_at <= :now AND e.status = 'entered'
"""


def daily_log_loss(s: Session, run_id: int, at: datetime) -> list[dict]:
    """Per race day: the model's log loss, and the early price's on the races that had one, beside the model's own."""
    races: dict[tuple, list] = defaultdict(list)
    for day, race, p, early, finish in s.execute(text(_SQL), {"run": run_id, "now": at}):
        races[(day, race)].append((p, early, finish == 1))
    days: dict = defaultdict(list)
    for (day, _), rows in races.items():
        p, early, won = (np.array(c, float) for c in zip(*rows, strict=True))
        if won.sum() == 0:
            continue
        w = won / won.sum()
        # Equal chances for every runner stand for a race with no price, not for a price.
        priced = np.isfinite(early).all() and np.ptp(early) > 1e-9
        days[day].append((-(w @ np.log(p / p.sum())), -(w @ np.log(early / early.sum())) if priced else np.nan))
    out = []
    for day, v in sorted(days.items()):
        model, market = np.array(v).T
        ok = np.isfinite(market)
        out.append(
            {
                "date": day.isoformat(),
                "races": len(v),
                "model": float(model.mean()),
                "priced_races": int(ok.sum()),
                "model_priced": float(model[ok].mean()) if ok.any() else None,
                "early_price": float(market[ok].mean()) if ok.any() else None,
            }
        )
    return out
