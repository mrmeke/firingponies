"""Track how a model's forecasts hold up as results arrive."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

_SQL = """
SELECT r.race_date, r.id, p.p_win, (p.components->>'morning_line')::float AS ml, x.finish_position
FROM predictions p JOIN entries e ON e.id = p.entry_id JOIN races r ON r.id = e.race_id
JOIN results x ON x.entry_id = e.id
WHERE p.model_run_id = :run AND x.known_at <= :now AND e.status = 'entered'
"""


def daily_log_loss(s: Session, run_id: int, at: datetime) -> list[dict]:
    races: dict[tuple, list] = defaultdict(list)
    for day, race, p, ml, finish in s.execute(text(_SQL), {"run": run_id, "now": at}):
        races[(day, race)].append((p, ml, finish == 1))
    days: dict = defaultdict(list)
    for (day, _), rows in races.items():
        p, ml, won = (np.array(c, float) for c in zip(*rows, strict=True))
        if won.sum() == 0:
            continue
        w = won / won.sum()
        line = -(w @ np.log(ml / ml.sum())) if np.isfinite(ml).all() else np.nan
        days[day].append((-(w @ np.log(p / p.sum())), line))
    return [
        {
            "date": day.isoformat(),
            "races": len(v),
            "model": float(np.mean([a for a, _ in v])),
            "morning_line": None if np.isnan([b for _, b in v]).any() else float(np.mean([b for _, b in v])),
        }
        for day, v in sorted(days.items())
    ]
