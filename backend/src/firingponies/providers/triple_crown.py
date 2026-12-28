"""Triple Crown starter file, 2024 to 2026: nine races, 115 finishers.

Supplied by the project owner. Results are adapted from the Wikipedia article for each race, under
CC BY-SA 4.0. It has real official payouts, final odds and named connections, which makes it a good check on
settlement and takeout. Nine races cannot test a model.

``reported_ratings.csv`` holds 30 published ratings (Beyer, Equibase, Brisnet, Today's Racing Digest). The
owner stated on 28 December 2026 that they hold the rights to use them. They are stored for display and kept
out of the models: 19 were published after the race they describe, and the rest were chosen afterwards. For
example, the only horses with a late-pace rating are the three that won the Derby.
"""

from __future__ import annotations

import zipfile
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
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
    RaceProvider,
    RaceRecord,
    RatingRecord,
    RunnerRecord,
)

FILES = ("races.csv", "runners.csv", "reported_ratings.csv")
# The file has no post times. These races go off in the early evening, Eastern time.
ASSUMED_POST_UTC = time(23, 0)
YARDS_PER_FURLONG = 220
# The file gives no publication dates, only "before" or "after" the race. A week is later than figures
# normally appear, and still earlier than the next race in the series.
AFTER_RACE_DELAY = timedelta(days=7)
BEFORE_RACE_LEAD = timedelta(hours=1)

# The same person under two spellings. Listed one by one, because guessing could merge two people.
ALIASES = {
    "Brad Cox": "Brad H. Cox",
    "Chad Brown": "Chad C. Brown",
    "D. Whitworth Beckman": "Whitworth D. Beckman",
    "Whit Beckman": "Whitworth D. Beckman",
    "Michael McCarthy": "Michael W. McCarthy",
    "Saffie A. Joseph Jr.": "Saffie Joseph Jr.",
    "Todd Pletcher": "Todd A. Pletcher",
    "John Velazquez": "John R. Velazquez",
    "Manny Franco": "Manuel Franco",
}


def directory() -> Path:
    return get_settings().data_dir / "triple_crown"


def unpack(archive: Path) -> Path:
    """Copy the tables this adapter reads out of the supplied zip."""
    out = directory()
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for name in FILES:
            if z.getinfo(name).file_size > 5_000_000:
                raise ValueError(f"{name} is unexpectedly large")
            (out / name).write_bytes(z.read(name))
    return out


def fractional(text: str) -> float:
    """'9-5' means 9 profit for 5 staked, so 2.8 returned per 1."""
    a, b = text.split("-")
    return float(a) / float(b) + 1


def _key(name: str) -> str:
    return " ".join(name.lower().split())


class TripleCrownProvider(RaceProvider):
    key = "triple_crown"
    name = "Triple Crown 2024 to 2026 (owner-supplied)"
    identity = "wikipedia"
    capabilities = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
    licence = Licence(
        status=LicenceStatus.ALLOWED,
        summary=(
            "Supplied by the project owner. Results adapted from Wikipedia contributors under CC BY-SA 4.0: "
            "credit the source, and share any redistributed version on the same terms. The 30 third-party ratings are "
            "used on the owner's statement that they hold the rights. Do not pass those on."
        ),
        terms_url="https://creativecommons.org/licenses/by-sa/4.0/",
        may_redistribute=False,
        may_use_commercially=True,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, path: Path | None = None) -> None:
        super().__init__()
        self.path = path or directory()

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        for name in FILES:
            if not (self.path / name).exists():
                raise FileNotFoundError(f"{self.path / name} is missing. Run `fp load-triple-crown <zip>` first.")
            self.documents.append((name, (self.path / name).read_bytes()))
        races = pd.read_csv(self.path / "races.csv", encoding="utf-8-sig")
        runners = pd.read_csv(self.path / "runners.csv", encoding="utf-8-sig")
        self.note(
            "post_time_assumed",
            "warning",
            "The file has no post times. 23:00 UTC is assumed for every race.",
            len(races),
        )
        ratings = pd.read_csv(self.path / "reported_ratings.csv", encoding="utf-8-sig")
        self.note(
            "rating_dates_estimated",
            "warning",
            "The ratings have no publication dates. Those marked after the race count as public a week later.",
            len(ratings),
        )
        self.note(
            "rating_source_unclear",
            "warning",
            "The 2024 Derby race-class level (200) links to a preview of Oaklawn Park on 3 February 2024, "
            "so it may describe a different race.",
        )
        fields = dict(tuple(runners.groupby("race_id")))
        rated = dict(tuple(ratings.groupby("race_id")))
        for r in races.itertuples(index=False):
            post = datetime.combine(date.fromisoformat(r.race_date), ASSUMED_POST_UTC, UTC)
            if (since and post < since) or (until and post >= until):
                continue
            race = self._race(r, fields[r.race_id], post)
            race.ratings = self._ratings(rated.get(r.race_id, ratings.iloc[:0]), post)
            yield race

    @staticmethod
    def _ratings(rows: pd.DataFrame, post: datetime) -> list[RatingRecord]:
        out = []
        for x in rows.itertuples(index=False):
            before = {"PRE_RACE": True, "POST_RACE": False}[x.observation_timing]
            out.append(
                RatingRecord(
                    source=x.provider,
                    metric=x.metric,
                    value=float(x.value),
                    published_before_race=before,
                    known_at=post - BEFORE_RACE_LEAD if before else post + AFTER_RACE_DELAY,
                    known_at_imputed=True,
                    horse_id=None if pd.isna(x.horse) else _key(x.horse),
                    source_url=x.source_url,
                    notes=None if pd.isna(x.notes) else x.notes,
                )
            )
        return out

    @staticmethod
    def _race(r, field: pd.DataFrame, post: datetime) -> RaceRecord:
        early, result_at = post - timedelta(days=1), post + timedelta(minutes=15)
        runners, payouts = [], []
        for h in field.itertuples(index=False):
            jockey, trainer = (ALIASES.get(x, x) for x in (h.jockey, h.trainer))
            runners.append(
                RunnerRecord(
                    horse_id=_key(h.horse),
                    horse_name=h.horse,
                    known_at=early,
                    known_at_imputed=True,
                    program_number=str(h.program_number),
                    age=3,  # all nine races are restricted to three-year-olds
                    jockey_id=_key(jockey),
                    jockey_name=jockey,
                    trainer_id=_key(trainer),
                    trainer_name=trainer,
                    has_result=True,
                    finish_position=int(h.finish_position),
                    finish_time_s=None
                    if pd.isna(h.runner_finish_time_seconds)
                    else float(h.runner_finish_time_seconds),
                    odds=[
                        OddsRecord(OddsKind.MORNING_LINE, fractional(h.morning_line_odds), early, True),
                        OddsRecord(OddsKind.FINAL, float(h.final_odds_decimal), post, True),
                    ],
                )
            )
            for pool, paid in (
                (PoolType.WIN, h.win_payout_usd_per_2),
                (PoolType.PLACE, h.place_payout_usd_per_2),
                (PoolType.SHOW, h.show_payout_usd_per_2),
            ):
                if paid > 0:
                    payouts.append(PayoutRecord(pool, str(h.program_number), float(paid) / 2, result_at))
        return RaceRecord(
            race_id=r.race_id,
            track_id=_key(r.track),
            track_name=r.track,
            track_country=r.country,
            race_date=date.fromisoformat(r.race_date),
            post_time=post,
            timezone_uncertain=True,
            breed=r.breed.lower(),
            discipline=Discipline.THOROUGHBRED,
            coverage=Coverage.COMPLETE,
            official_starters=int(r.field_size),
            currency="USD",
            source_url=r.results_source_url,
            surface=r.surface.lower(),
            distance_yards=round(r.distance_furlongs * YARDS_PER_FURLONG),
            going=r.track_condition,
            race_class=f"{r.race_name} (Grade {r.grade_number})",
            purse=float(r.purse_usd),
            status=RaceStatus.OFFICIAL,
            known_at=early,
            known_at_imputed=True,
            result_known_at=result_at,
            result_known_at_imputed=True,
            runners=runners,
            payouts=payouts,
        )
