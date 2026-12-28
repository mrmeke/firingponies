"""Korean races from a public copy of the KRA open data, for use until the official download has run.

The copy is a third party's SQLite database of KRA API responses (github.com/Purplusnow/horse.koreanblog.xyz).
KRA places no restriction on reusing its data, but this is still second hand, so:

- every record goes through the same parser as the official feed;
- races are stored under the official source's identity, so an official download replaces them and nothing is
  counted twice. ``source_url`` shows which source each race came from;
- the third party's own predictions, simulations and commentary are not read.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from ..config import get_settings
from .base import Capability, Licence, LicenceStatus, RaceProvider, RaceRecord
from .http import SourceError
from .kra import KraProvider, months
from .kra_format import KST, MEET_NAMES, build_calls, build_races

URL = "https://github.com/Purplusnow/horse.koreanblog.xyz"
FILE = "horseai.sqlite"
ARCHIVE = "horseai.sqlite.zst"
POOL_NAMES = {
    "WIN": "단식", "PLC": "연식", "QNL": "복식", "EXA": "쌍식", "QPL": "복연", "TLA": "삼복", "TRI": "삼쌍",
}  # fmt: skip

_ROWS = """
SELECT r.race_key, r.meet, r.rc_date AS rcDate, r.rc_no AS rcNo, r.rc_name AS rcName, r.distance AS rcDist,
       r.grade AS rank, r.age_cond AS ageCond, r.budam_type AS budam, r.post_time AS stTime, r.field_size AS dusu,
       r.prize1 AS chaksun1, r.weather, r.track_cond AS track,
       x.chul_no AS chulNo, x.hr_no AS hrNo, x.hr_name AS hrName, x.ord, x.jk_no AS jkNo, x.jk_name AS jkName,
       x.tr_no AS trNo, x.tr_name AS trName, x.burden AS wgBudam, x.rating, x.horse_weight, x.weight_delta,
       x.record_sec AS rcTime, x.win_odds AS winOdds, x.gear AS hrTool, x.age, x.sex,
       x.s1f_rank, x.g1f_rank, x.c1_rank, x.c2_rank, x.c3_rank, x.c4_rank, x.s1f_sec, x.g3f_sec, x.g1f_sec,
       e.ow_no AS owNo, e.ow_name AS owName, x.raw_json AS raw_result, e.raw_json AS raw_card
FROM races r JOIN results x USING (race_key) LEFT JOIN entries e USING (race_key, hr_no)
WHERE r.rc_date BETWEEN ? AND ? ORDER BY r.race_key, x.chul_no
"""


def path() -> Path:
    return get_settings().data_dir / "kra_copy" / FILE


def _calls(r: dict) -> list:
    meet, finish, metres = MEET_NAMES[r["meet"]], r["rcTime"], r["rcDist"]
    late = {"G3F": r["g3f_sec"], "G1F": r["g1f_sec"]}
    if meet == 2:  # Jeju gives the time for the last stretch, not the time at the point
        late = {p: finish - t if t and finish and finish > t else None for p, t in late.items()}
    # The copy keeps corners and Busan's distance markers in the same columns.
    corners = ("C1", "C2", "C3", "C4") if meet in (1, 2) else ("G8F", "G6F", "G4F", "G3F")
    spots = {"S1F": r["s1f_rank"], "G1F": r["g1f_rank"]}
    spots |= dict(zip(corners, (r["c1_rank"], r["c2_rank"], r["c3_rank"], r["c4_rank"]), strict=True))
    return build_calls({"S1F": r["s1f_sec"], **late}, spots, metres, finish)


class KraCopyProvider(RaceProvider):
    key = "kra_copy"
    name = "Public copy of KRA open data (unofficial)"
    writes_as = KraProvider.key
    capabilities = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
    licence = Licence(
        status=LicenceStatus.CAUTION,
        summary=(
            "The data is KRA open data, which carries no restriction on use. The copy itself is a third party's, "
            "with no licence stated, so it is second hand: replace it with the official download."
        ),
        terms_url=URL,
        may_redistribute=False,
        may_use_commercially=None,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, file: Path | None = None) -> None:
        super().__init__()
        self.file = file or path()

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        if not self.file.exists():
            raise FileNotFoundError(f"{self.file} is missing. Run `fp load-kra-copy <horseai.sqlite.zst>` first.")
        archive = self.file.with_name(ARCHIVE)
        if archive.exists():
            self.documents.append((f"{URL}/releases/tag/db-state", archive.read_bytes()))
        con = sqlite3.connect(f"file:{self.file}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            span = con.execute("SELECT min(rc_date), max(rc_date) FROM races").fetchone()
            if not span[0]:
                raise SourceError("the copy holds no races")
            first, last = (date.fromisoformat(x) for x in span)
            paid = defaultdict(list)
            for r in con.execute("SELECT race_key, pool, combo, odds FROM dividends WHERE odds > 0"):
                horses = "".join(chr(0x2460 + int(n) - 1) for n in r["combo"].split("-"))
                paid[r["race_key"]].append((POOL_NAMES[r["pool"]], f"{horses}-{r['odds']}"))
            for month in months(first, last):
                lo, hi = f"{month[:4]}-{month[4:]}-01", f"{month[:4]}-{month[4:]}-31"
                if since and hi < f"{since.astimezone(KST):%Y-%m-%d}":
                    continue
                yield from self._month(con, lo, hi, paid, since, until)
        finally:
            con.close()
        self.note(
            "second_hand_source", "warning",
            "Korean races come from an unofficial copy of KRA data. Run `fp kra-backfill` with a key to replace them.",
            1,
        )  # fmt: skip
        self.note(
            "timestamps_estimated", "info",
            "Post times are real. Publication times are estimated: cards two days before, results 20 minutes after.",
            1,
        )  # fmt: skip

    def _month(self, con, lo, hi, paid, since, until) -> Iterable[RaceRecord]:
        rows, cards, dividends = [], [], []
        for r in map(dict, con.execute(_ROWS, (lo, hi))):
            r["_calls"] = _calls(r)
            raw_result, raw_card = r.pop("raw_result"), r.pop("raw_card")
            weight, change = r["horse_weight"], r["weight_delta"]
            r["wgHr"] = f"{weight:g}({change if change is not None else ''})" if weight else None
            # Recent rows keep KRA's own record, which holds more than the copy's columns.
            cards.append(json.loads(raw_card) if raw_card else r)
            rows.append({**json.loads(raw_result), "race_key": r["race_key"]} if raw_result else r)
        for r in {r["race_key"]: r for r in rows}.values():
            ident = {k: r[k] for k in ("meet", "rcDate", "rcNo")}
            dividends.extend({**ident, "pool": p, "odds": o} for p, o in paid.get(r["race_key"], ()))
        for race in build_races(rows, cards=cards, dividends=dividends, source_url=URL):
            if (since is None or race.post_time >= since) and (until is None or race.post_time < until):
                yield race
