"""Research dataset bundled with the ``ohenery`` R package (Steven E. Pav, LGPL-3).

Real starters, final pools and top-three finishes from 64 tracks in March 2019. The upstream source is
not documented, so the licence status is CAUTION. See docs/01-data-providers.md.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd

from ..config import get_settings
from ..orm import Coverage, Discipline, OddsKind, PoolType, RaceStatus
from .base import (
    Capability,
    Licence,
    LicenceStatus,
    OddsRecord,
    PoolRecord,
    RaceProvider,
    RaceRecord,
    RunnerRecord,
)

COMMIT = "cf057a80ebdcd691119f339dce793cdc7d4cc9cc"
SHA256 = "f388b7668449ac283a88ec57980e88a2e4620acb620b7f33335872d5a4f51a60"
URL = f"https://raw.githubusercontent.com/shabbychef/ohenery/{COMMIT}/data-raw/race_data.csv"

# The source has no capture times. These are assumptions, and every row says so via *_imputed.
MORNING_LINE_LEAD = timedelta(hours=18)
RESULT_LAG = timedelta(minutes=15)
# Racing activity stops between about 07:00 and 11:00 UTC, so that is where one race day ends.
DAY_BOUNDARY = timedelta(hours=8)


def dataset_path() -> Path:
    return get_settings().data_dir / "ohenery" / "race_data.csv"


def download(source: Path | None = None) -> Path:
    """Fetch the pinned file, or copy a local one, and verify its hash either way."""
    payload = (
        source.read_bytes() if source else httpx.get(URL, follow_redirects=True, timeout=60).raise_for_status().content
    )
    digest = hashlib.sha256(payload).hexdigest()
    if digest != SHA256:
        raise ValueError(f"hash mismatch: expected {SHA256}, got {digest}")
    path = dataset_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


DISCIPLINES = {"Thoroughbred": Discipline.THOROUGHBRED, "Harness": Discipline.HARNESS}


def _opt(value, cast):
    return None if pd.isna(value) else cast(value)


class OheneryProvider(RaceProvider):
    key = "ohenery"
    name = "ohenery race_data (March 2019)"
    capabilities = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
    licence = Licence(
        status=LicenceStatus.CAUTION,
        summary=(
            "Published under LGPL-3, but the author does not say where the data came from. "
            "Use for private research validation only; do not redistribute or use commercially."
        ),
        terms_url="https://github.com/shabbychef/ohenery",
        may_redistribute=False,
        may_use_commercially=None,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, path: Path | None = None) -> None:
        super().__init__()
        self.path = path or dataset_path()

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        if not self.path.exists():
            raise FileNotFoundError(f"{self.path} is missing. Run `fp fetch-ohenery` first.")
        payload = self.path.read_bytes()
        self.documents.append((URL, payload))
        df = pd.read_csv(self.path)
        df["post"] = pd.to_datetime(df["CorrectedPostTime"], utc=True)

        corrupt = df["HorseName"].isna() | df["post"].isna()
        bad_events = df.loc[corrupt, "EventId"].unique()
        if len(bad_events):
            self.note(
                "corrupt_runner_rows",
                "critical",
                f"Races {sorted(int(x) for x in bad_events)} contain runners with no name or post time. "
                "The whole race is excluded, because a partial field gives wrong probabilities.",
                int(corrupt.sum()),
            )
            df = df[~df["EventId"].isin(bad_events)]

        sentinel = df["PostPosition"] == 99
        if sentinel.any():
            self.note("sentinel_post_position", "warning", "Post position 99 treated as missing.", int(sentinel.sum()))
            df.loc[sentinel, "PostPosition"] = float("nan")

        if since is not None:
            df = df[df["post"] >= since]
        if until is not None:
            df = df[df["post"] < until]

        for event_id, g in df.sort_values("post", kind="stable").groupby("EventId", sort=False):
            yield self._race(int(event_id), g)

    @staticmethod
    def _race(event_id: int, g: pd.DataFrame) -> RaceRecord:
        head = g.iloc[0]
        post = head["post"].to_pydatetime()
        line_at = post - MORNING_LINE_LEAD
        first_places = int((g["Finish"] == 1).sum())
        runners = []
        for row in g.itertuples(index=False):
            finish = _opt(row.Finish, int)
            odds = []
            if not pd.isna(row.MorningLine):
                # Quoted as profit per 1 staked (0.40 to 80), so total return is one more.
                odds.append(OddsRecord(OddsKind.MORNING_LINE, float(row.MorningLine) + 1.0, line_at, True))
            runners.append(
                RunnerRecord(
                    horse_id=str(int(row.HorseId)),
                    horse_name=str(row.HorseName),
                    known_at=line_at,
                    known_at_imputed=True,
                    post_position=_opt(row.PostPosition, int),
                    program_number=None,
                    age=_opt(row.Age, int),
                    sex=_opt(row.Sex, str),
                    weight_lbs=_opt(row.Weight_lbs, float),
                    medication=_opt(row.Medication, str),
                    has_result=first_places > 0,
                    finish_position=finish,
                    dead_heat=finish is not None and int((g["Finish"] == finish).sum()) > 1,
                    odds=odds,
                    pools=[
                        PoolRecord(PoolType.WIN, float(row.WN_pool), True, post),
                        PoolRecord(PoolType.PLACE, float(row.PL_pool), True, post),
                        PoolRecord(PoolType.SHOW, float(row.SH_pool), True, post),
                    ],
                )
            )
        surface = _opt(head["SurfaceText"], str)
        track = int(head["TrackId"])
        return RaceRecord(
            race_id=str(event_id),
            track_id=str(track),
            track_name=f"Track {track} (name removed by source)",
            track_anonymised=True,
            race_date=(post.astimezone(UTC) - DAY_BOUNDARY).date(),
            post_time=post,
            timezone_uncertain=True,
            race_number=_opt(head["RaceNum"], int),
            breed=str(head["Type"]).lower(),
            discipline=DISCIPLINES[str(head["Type"])],
            coverage=Coverage.COMPLETE,
            surface=surface.lower() if surface else None,
            distance_yards=_opt(head["Yards"], int),
            status=RaceStatus.OFFICIAL if first_places else RaceStatus.SCHEDULED,
            known_at=line_at,
            known_at_imputed=True,
            result_known_at=post + RESULT_LAG,
            result_known_at_imputed=True,
            runners=runners,
        )
