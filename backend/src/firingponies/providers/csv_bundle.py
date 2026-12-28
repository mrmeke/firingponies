"""Import data you already hold a licence for.

Point ``FP_CSV_BUNDLE_DIR`` at a folder containing ``races.csv`` and ``runners.csv``, and optionally
``odds.csv`` and ``payouts.csv``. Times are ISO 8601 with an offset. Column reference: docs/08-csv-format.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

import pandas as pd

from ..config import get_settings
from ..orm import Coverage, Discipline, OddsKind, PoolType, RaceStatus
from .base import (
    Capability,
    Licence,
    LicenceStatus,
    OddsRecord,
    PayoutRecord,
    PoolRecord,
    RaceProvider,
    RaceRecord,
    RunnerRecord,
)

RACES_REQUIRED = {
    "race_id",
    "track_id",
    "track_name",
    "race_date",
    "post_time",
    "breed",
    "known_at",
    "discipline",
    "coverage",
}
RUNNERS_REQUIRED = {"race_id", "horse_id", "horse_name", "known_at"}


def _blank_to_none(value):
    return None if pd.isna(value) or value == "" else value


class CsvBundleProvider(RaceProvider):
    key = "csv_bundle"
    name = "CSV bundle (your licensed data)"
    refresh_minutes = 5
    capabilities = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
    licence = Licence(
        status=LicenceStatus.CAUTION,
        summary="Governed by your own agreement with whoever supplied the files. Acknowledge once you hold one.",
    )

    def __init__(self, directory: Path | None = None) -> None:
        super().__init__()
        directory = directory or get_settings().csv_bundle_dir
        if directory is None:
            raise ValueError("FP_CSV_BUNDLE_DIR is not set")
        self.dir = Path(directory)

    def _read(self, name: str, required: set[str], optional_file: bool = False) -> pd.DataFrame | None:
        path = self.dir / name
        if not path.exists():
            if optional_file:
                return None
            raise FileNotFoundError(path)
        self.documents.append((str(path), path.read_bytes()))
        df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"{name} is missing columns: {sorted(missing)}")
        return df

    @staticmethod
    def _time(value, column: str) -> datetime | None:
        value = _blank_to_none(value)
        if value is None:
            return None
        t = datetime.fromisoformat(value)
        if t.tzinfo is None:
            raise ValueError(f"{column} needs a UTC offset: {value!r}")
        return t

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        races = self._read("races.csv", RACES_REQUIRED)
        runners = self._read("runners.csv", RUNNERS_REQUIRED)
        odds = self._read("odds.csv", {"race_id", "horse_id", "kind", "captured_at"}, True)
        payouts = self._read(
            "payouts.csv", {"race_id", "pool_type", "combination", "return_per_unit", "known_at"}, True
        )
        by_race = dict(tuple(runners.groupby("race_id")))
        odds_by = dict(tuple(odds.groupby(["race_id", "horse_id"]))) if odds is not None else {}
        pay_by = dict(tuple(payouts.groupby("race_id"))) if payouts is not None else {}

        for rec in races.to_dict("records"):
            r = {k: _blank_to_none(v) for k, v in rec.items()}
            post = self._time(r["post_time"], "post_time")
            if (since and post < since) or (until and post >= until):
                continue
            field = by_race.get(r["race_id"])
            if field is None:
                self.note("race_without_runners", "critical", f"Race {r['race_id']} has no runners and was skipped.")
                continue
            result_at = self._time(r.get("result_known_at"), "result_known_at")

            def num(key, cast=float, src=r):
                v = src.get(key)
                return None if v is None else cast(float(v))

            out = []
            for raw in field.to_dict("records"):
                h = {k: _blank_to_none(v) for k, v in raw.items()}
                runner = RunnerRecord(
                    horse_id=h["horse_id"],
                    horse_name=h["horse_name"],
                    known_at=self._time(h["known_at"], "known_at"),
                    scratched_at=self._time(h.get("scratched_at"), "scratched_at"),
                    post_position=num("post_position", int, h),
                    age=num("age", int, h),
                    weight_lbs=num("weight_lbs", float, h),
                    official_rating=num("official_rating", float, h),
                    body_weight_kg=num("body_weight_kg", float, h),
                    body_weight_change_kg=num("body_weight_change_kg", float, h),
                    finish_position=num("finish_position", int, h),
                    finish_time_s=num("finish_time_s", float, h),
                    beaten_lengths=num("beaten_lengths", float, h),
                    dead_heat=str(h.get("dead_heat")).lower() in {"1", "true"},
                    **{
                        k: h.get(k)
                        for k in (
                            "program_number sex medication equipment jockey_id jockey_name trainer_id "
                            "trainer_name owner_id owner_name sire dam damsire outcome"
                        ).split()
                    },
                )
                runner.has_result = result_at is not None and runner.scratched_at is None
                group = odds_by.get((r["race_id"], h["horse_id"]))
                for o in group.to_dict("records") if group is not None else []:
                    at = self._time(o["captured_at"], "captured_at")
                    if (price := _blank_to_none(o.get("decimal_odds"))) is not None:
                        runner.odds.append(OddsRecord(OddsKind(o["kind"]), float(price), at))
                    if (amount := _blank_to_none(o.get("pool_amount"))) is not None:
                        pool = PoolType(_blank_to_none(o.get("pool_type")) or "win")
                        runner.pools.append(PoolRecord(pool, float(amount), o["kind"] == "final", at))
                out.append(runner)
            pay = pay_by.get(r["race_id"])
            yield RaceRecord(
                race_id=r["race_id"],
                track_id=r["track_id"],
                track_name=r["track_name"],
                track_country=r.get("track_country"),
                race_date=datetime.fromisoformat(r["race_date"]).date(),
                post_time=post,
                race_number=num("race_number", int),
                breed=r["breed"].lower(),
                discipline=Discipline(r["discipline"].lower()),
                coverage=Coverage(r["coverage"].lower()),
                official_starters=num("official_starters", int),
                currency=r.get("currency"),
                claiming_price=num("claiming_price"),
                restrictions=r.get("restrictions"),
                source_url=r.get("source_url"),
                surface=r["surface"].lower() if r.get("surface") else None,
                distance_yards=num("distance_yards", int),
                going=r.get("going"),
                race_class=r.get("race_class"),
                class_level=num("class_level"),
                purse=num("purse"),
                known_at=self._time(r["known_at"], "known_at"),
                status=RaceStatus.OFFICIAL if result_at else RaceStatus(r.get("status") or "scheduled"),
                result_known_at=result_at,
                runners=out,
                payouts=[
                    PayoutRecord(
                        PoolType(p["pool_type"]),
                        p["combination"],
                        float(p["return_per_unit"]),
                        self._time(p["known_at"], "known_at"),
                    )
                    for p in (pay.to_dict("records") if pay is not None else [])
                ],
            )
