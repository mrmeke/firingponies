"""Regional and international results pack, 2024 to 2026, supplied by the project owner.

Adapted from Wikipedia under CC BY-SA 4.0. It holds 125 qualifying races with at most the first five
finishers, and 54 winner-only records with no date. **None of it can train or test a model:** the losers are
missing, so any chance worked out from it would be far too high. It is loaded for horse histories.

The pack also repeats the nine Triple Crown races. Those rows are skipped, because the triple_crown adapter
already supplies them. Both adapters share one set of horses, so a horse's record joins up.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

from ..config import get_settings
from ..orm import Coverage, Discipline, RaceStatus
from .base import (
    Capability,
    Licence,
    LicenceStatus,
    RaceProvider,
    RaceRecord,
    ReferenceRecord,
    RunnerRecord,
)

FILE = "Racing_2024-2026_Expanded_Results.csv"
YARDS_PER_FURLONG = 220
TRACK_FIXES = {"King AbdulazizRacetrack": "King Abdulaziz Racetrack"}
COUNTRY = {
    "USA": "USA", "Canada": "CAN", "Japan": "JPN", "United Kingdom": "GBR", "Ireland": "IRL",
    "United Arab Emirates": "ARE", "France": "FRA", "Saudi Arabia": "SAU",
}  # fmt: skip
# No post times are given. These put each race on its own local date, and nothing finer should be read into them.
ASSUMED_POST_UTC = {"USA": 21, "CAN": 21, "JPN": 6, "GBR": 14, "IRL": 14, "FRA": 14, "ARE": 14, "SAU": 14}
_SUFFIX = re.compile(r"\s*\((?:[A-Z]{2,3})\)$")


def directory() -> Path:
    return get_settings().data_dir / "regional_index"


def unpack(archive: Path) -> Path:
    out = directory()
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        if z.getinfo(FILE).file_size > 20_000_000:
            raise ValueError(f"{FILE} is unexpectedly large")
        (out / FILE).write_bytes(z.read(FILE))
    return out


def horse_key(name: str) -> str:
    """'Forever Young (JPN)' and 'Forever Young' are one horse here."""
    return " ".join(_SUFFIX.sub("", name).lower().split())


def _num(value: str) -> float | None:
    return float(value) if value else None


class RegionalIndexProvider(RaceProvider):
    key = "regional_index"
    name = "Regional and international index 2024 to 2026 (owner-supplied, incomplete fields)"
    identity = "wikipedia"
    capabilities = frozenset({Capability.RACES, Capability.RESULTS})
    licence = Licence(
        status=LicenceStatus.ALLOWED,
        summary=(
            "Supplied by the project owner. Adapted from Wikipedia contributors under CC BY-SA 4.0: credit the "
            "source, and share any redistributed version on the same terms."
        ),
        terms_url="https://creativecommons.org/licenses/by-sa/4.0/",
        may_redistribute=True,
        may_use_commercially=True,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, path: Path | None = None) -> None:
        super().__init__()
        self.path = path or directory()

    def _rows(self) -> pd.DataFrame:
        f = self.path / FILE
        if not f.exists():
            raise FileNotFoundError(f"{f} is missing. Run `fp load-pack <zip>` first.")
        if not self.documents:
            self.documents.append((FILE, f.read_bytes()))
        return pd.read_csv(f, encoding="utf-8-sig", dtype=str, keep_default_na=False)

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        df = self._rows()
        partial = df[df["coverage_level"] == "TOP_FINISHERS_ONLY"]
        self.note(
            "incomplete_fields",
            "warning",
            "Only the first few finishers are listed. Shown as history; never used for models or backtests.",
            partial["race_id"].nunique(),
        )
        self.note(
            "post_time_assumed", "warning", "The file has no post times. Only the date is real.",
            partial["race_id"].nunique(),
        )  # fmt: skip
        for race_id, g in partial.groupby("race_id", sort=False):
            r = g.iloc[0]
            country = COUNTRY[r["country"]]
            day = date.fromisoformat(r["race_date"])
            post = datetime.combine(day, time(ASSUMED_POST_UTC[country]), UTC)
            if (since and post < since) or (until and post >= until):
                continue
            track = TRACK_FIXES.get(r["track"], r["track"])
            early = post - timedelta(days=1)
            yield RaceRecord(
                race_id=race_id,
                track_id=" ".join(track.lower().split()),
                track_name=track,
                track_country=country,
                race_date=day,
                post_time=post,
                timezone_uncertain=True,
                breed=r["breed"].lower(),
                discipline=Discipline.THOROUGHBRED,
                coverage=Coverage.TOP_FINISHERS,
                surface=r["surface"].lower() or None,
                distance_yards=round(float(r["distance_furlongs"]) * YARDS_PER_FURLONG),
                race_class=" · ".join(x for x in (r["race_name"], r["race_class"]) if x),
                purse=_num(r["purse_usd"]),
                currency=r["purse_currency"] or None,
                source_url=r["results_source_url"],
                status=RaceStatus.OFFICIAL,
                known_at=early,
                known_at_imputed=True,
                result_known_at=post + timedelta(days=1),
                result_known_at_imputed=True,
                runners=[
                    RunnerRecord(
                        horse_id=horse_key(h.horse),
                        horse_name=_SUFFIX.sub("", h.horse),
                        known_at=early,
                        known_at_imputed=True,
                        has_result=True,
                        finish_position=int(h.finish_position),
                    )
                    for h in g.itertuples(index=False)
                ],
            )

    def fetch_reference(self) -> Iterable[ReferenceRecord]:
        df = self._rows()
        for r in df[df["coverage_level"] == "WINNER_ONLY"].itertuples(index=False):
            furlongs = _num(r.distance_furlongs)
            yield ReferenceRecord(
                external_id=r.race_id,
                race_name=r.race_name,
                race_year=int(r.race_year),
                track_name=r.track,
                country=COUNTRY[r.country],
                surface=r.surface.lower() or None,
                distance_yards=round(furlongs * YARDS_PER_FURLONG) if furlongs else None,
                race_class=r.race_class or None,
                horse_name=r.horse,
                jockey=r.jockey or None,
                trainer=r.trainer or None,
                finish_position=int(r.finish_position),
                finish_time_s=_num(r.runner_finish_time_seconds),
                source_url=r.results_source_url,
            )
