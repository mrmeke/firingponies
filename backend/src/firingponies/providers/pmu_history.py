"""French racing, 2014 to May 2026: a public archive of PMU race records.

Source: huggingface.co/datasets/annaelmoussa/horse-racing-france, file ``data/source/raw.tar.gz``. It holds the
original JSON for every French meeting. What makes it valuable is that each runner carries two prices with the
time each was read: a reference price, usually about 30 minutes before the start, and the last direct price.

Kept out on purpose: career totals, earnings and the ``musique`` form string. They describe the horse at the
moment of the request, and it is not known whether that was before or after the race.
"""

from __future__ import annotations

import json
import re
import sqlite3
import tarfile
import zlib
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config import get_settings
from ..orm import Coverage, Discipline, OddsKind, PoolType, RaceStatus
from .base import (
    Capability,
    Licence,
    LicenceStatus,
    OddsRecord,
    PayoutRecord,
    PoolTotalRecord,
    RaceProvider,
    RaceRecord,
    RunnerRecord,
)

URL = "https://huggingface.co/datasets/annaelmoussa/horse-racing-france"
PARIS = ZoneInfo("Europe/Paris")
METRE = 1.0936133
KG = 2.20462262

POOLS = {
    "SIMPLE_GAGNANT": PoolType.WIN, "SIMPLE_PLACE": PoolType.PLACE, "COUPLE_GAGNANT": PoolType.QUINELLA,
    "COUPLE_PLACE": PoolType.QUINELLA_PLACE, "COUPLE_ORDRE": PoolType.EXACTA, "TRIO": PoolType.TRIO,
    "TRIO_ORDRE": PoolType.TRIFECTA,
}  # fmt: skip
OUTCOMES = {
    "DISQUALIFIE_POUR_ALLURE_IRREGULIERE": "broke_gait",
    "DISQUALIFIE_POTEAU_GALOP": "broke_gait",
    "ARRETE": "pulled_up",
    "TOMBE": "fell",
    "DISTANCE": "disqualified",
    "DEROBE": "ran_out",
    "RESTE_AU_POTEAU": "left_at_start",
}
REACH = {"NATIONAL": "national", "REGIONAL": "regional", "LOCAL": "local"}
SEXES = {"MALES": "C", "HONGRES": "G", "FEMELLES": "F"}
GOING = {
    "sec": "firm", "très léger": "firm", "léger": "good to firm", "bon léger": "good to firm", "bon": "good",
    "bon souple": "good to soft", "souple": "soft", "très souple": "very soft", "collant": "holding",
    "lourd": "heavy", "très lourd": "heavy", "profond": "heavy", "psf": "standard", "psf standard": "standard",
    "psf rapide": "standard to fast", "psf tres rapide": "standard to fast", "psf lente": "slow",
}  # fmt: skip
CLASSES = {"GROUPE_I": ("group 1", 10.0), "GROUPE_II": ("group 2", 9.0), "GROUPE_III": ("group 3", 8.0)}
KINDS = {
    "HANDICAP": "handicap", "A_RECLAMER": "claiming", "COURSE_A_CONDITION": "conditions", "AMATEURS": "amateur riders",
    "APPRENTIS": "apprentice riders", "NATIONALE": "national", "EUROPEENNE": "european", "INTERNATIONALE": "open",
}  # fmt: skip


def folder() -> Path:
    return get_settings().data_dir / "pmu_history"


def unpack(archive: Path) -> int:
    """Index the archive's 313,000 small files in one database, unchanged but compressed."""
    out = folder() / "records.sqlite"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE records (kind TEXT, key TEXT, body BLOB, PRIMARY KEY (kind, key)) WITHOUT ROWID")
    n = 0
    with tarfile.open(archive, "r|gz") as tar:
        for m in tar:
            kind, name = Path(m.name).parent.name, Path(m.name).name
            if m.isfile() and not name.startswith(".") and kind in ("programmes", "participants", "rapports"):
                body = zlib.compress(tar.extractfile(m).read(), 6)
                con.execute("INSERT INTO records VALUES (?, ?, ?)", (kind, name.removesuffix(".json"), body))
                n += 1
    con.commit()
    con.close()
    tmp.replace(out)
    return n


def when(ms) -> datetime | None:
    return datetime.fromtimestamp(ms / 1000, UTC) if ms else None


def _going(c: dict) -> str | None:
    text = ((c.get("penetrometre") or {}).get("intitule") or "").replace("ï¿½", "è").strip().lower()
    return GOING.get(text.replace("leger", "léger"))


def _surface(c: dict, trot: bool) -> str | None:
    if trot:
        return "turf" if c.get("typePiste") in ("HERBE", "GAZON") else "dirt"
    if ((c.get("penetrometre") or {}).get("intitule") or "").upper().startswith("PSF"):
        return "all-weather"
    return {"HERBE": "turf", "GAZON": "turf", "SABLE": "dirt", "DIRT": "dirt"}.get(c.get("typePiste"))


def _breed(runners: list[dict], trot: bool) -> str:
    if trot:
        return "trotter"
    kinds = {(p.get("race") or "").split()[0] for p in runners if p.get("race")}
    if kinds and kinds <= {"ARABE", "ANGLO"}:
        return "arabian"
    return "thoroughbred"


def _runner(p: dict, post: datetime, trot: bool, metres: int, known: datetime) -> RunnerRecord:
    out = p.get("statut") == "NON_PARTANT"
    names = [(p.get(k) or "").strip().upper() for k in ("nom", "nomMere", "nomPere")]
    weight = None if trot else p.get("handicapPoids") or p.get("poids")
    place, incident = p.get("ordreArrivee"), p.get("incident")
    kit = [x for x in (p.get("oeilleres"), p.get("deferre")) if x and x != "SANS_OEILLERES"]
    driver, trainer = (p.get("driver") or p.get("jockey") or "").strip(), (p.get("entraineur") or "").strip()
    own = p.get("handicapDistance") if trot else None
    odds = []
    for field, kind in (("dernierRapportReference", OddsKind.INDICATIVE), ("dernierRapportDirect", OddsKind.FINAL)):
        q = p.get(field) or {}
        read = when(q.get("dateRapport"))
        price = q.get("rapport") or 0
        # A reference price read after the start would not be a price from before the race.
        if not out and read and price >= 1 and (kind is OddsKind.FINAL or read < post):
            odds.append(OddsRecord(kind, float(price), read))
    ran = not out
    return RunnerRecord(
        horse_id="|".join(names), horse_name=names[0], known_at=known, known_at_imputed=True,
        program_number=str(p["numPmu"]), post_position=p.get("placeCorde") or None, age=p.get("age"),
        sex=SEXES.get(p.get("sexe")), weight_lbs=round(weight / 10 * KG, 1) if weight else None,
        official_rating=p.get("handicapValeur") or None, equipment=", ".join(kit).lower()[:80] or None,
        own_distance_yards=round(own * METRE) if own and own != metres else None,
        jockey_id=driver.upper() or None, jockey_name=driver or None,
        trainer_id=trainer.upper() or None, trainer_name=trainer or None,
        owner_id=(p.get("proprietaire") or "").strip().upper()[:80] or None,
        owner_name=(p.get("proprietaire") or "").strip()[:120] or None,
        sire=names[2] or None, dam=names[1] or None, damsire=(p.get("nomPereMere") or "").strip().upper() or None,
        scratched_at=post - timedelta(hours=1) if out else None,
        has_result=ran, finish_position=place if ran and place and not incident else None,
        finish_time_s=p["tempsObtenu"] / 1000 if ran and trot and p.get("tempsObtenu") and not incident else None,
        outcome=OUTCOMES.get(incident), odds=odds,
    )  # fmt: skip


def win_paid(payouts: list[dict]) -> float | None:
    """Euros paid to winning win-pool tickets: tickets, counted in base stakes, times the return on a base stake."""
    for pool in payouts:
        if pool.get("typePari") == "SIMPLE_GAGNANT" and not pool.get("rembourse"):
            each = [(r.get("nombreGagnants") or 0) * (r.get("dividendePourUneMiseDeBase") or 0) / 100
                    for r in pool.get("rapports") or ()]  # fmt: skip
            return round(sum(each), 2) or None
    return None


def build_race(day: date, meeting: dict, c: dict, runners: list[dict], payouts: list[dict]) -> RaceRecord | None:
    post, code = when(c.get("heureDepart")), c.get("specialite") or ""
    trot = code.startswith("TROT")
    if post is None or not runners:
        return None
    metres = c.get("distance") or 0
    metres = metres * 1000 if (c.get("distanceUnit") == "KILOMETRE") else metres
    known = post - timedelta(days=1)
    riders = [_runner(p, post, trot, metres, known) for p in runners]
    winners = [h for h in riders if h.finish_position == 1]
    for h in winners if len(winners) > 1 else ():
        h.dead_heat = True
    cancelled = (c.get("statut") or "").startswith("COURSE_ANNULEE") or c.get("categorieStatut") == "ANNULEE"
    done = bool(winners) and not cancelled
    if not done:
        for h in riders:
            h.has_result, h.finish_position, h.finish_time_s, h.outcome = False, None, None, None
            h.odds = [o for o in h.odds if o.kind is OddsKind.INDICATIVE]
    settled = post + timedelta(minutes=20)
    paid = []
    for pool in payouts if done else ():
        kind = POOLS.get(pool.get("typePari"))
        for r in pool.get("rapports") or () if kind and not pool.get("rembourse") else ():
            horses, each = str(r.get("combinaison") or ""), r.get("dividendePourUnEuro")
            if each and re.fullmatch(r"\d+(-\d+)*", horses):
                ordered = kind in (PoolType.EXACTA, PoolType.TRIFECTA)
                combo = horses if ordered else "-".join(sorted(horses.split("-"), key=int))
                paid.append(PayoutRecord(kind, combo, each / 100, settled))
    paid = list({(x.pool_type, x.combination): x for x in paid}.values())
    won = win_paid(payouts) if done else None
    category = c.get("categorieParticularite") or ""
    label, level = CLASSES.get(category, (None, None))
    label = label or next((v for k, v in KINDS.items() if category.startswith(k)), None)
    extra = [x.replace("_", " ").lower() for x in (c.get("conditionAge"), c.get("conditionSexe")) if x]
    extra += ["ridden"] * (code == "TROT_MONTE") + ["autostart"] * category.endswith("AUTOSTART")
    claim = [p["tauxReclamation"] for p in runners if p.get("tauxReclamation")]
    sky = (meeting.get("meteo") or {}).get("nebulositeLibelleCourt")
    track = meeting["hippodrome"]
    return RaceRecord(
        race_id=f"{day}_R{meeting['numOfficiel']}_C{c['numOrdre']}", track_id=track["code"],
        track_name=track["libelleCourt"].title(), race_date=day, post_time=post, breed=_breed(runners, trot),
        known_at=known, known_at_imputed=True, runners=riders, race_number=c["numOrdre"],
        discipline=Discipline.HARNESS if trot else Discipline.JUMPS if code == "OBSTACLE"
        else Discipline.ARABIAN if _breed(runners, trot) == "arabian" else Discipline.THOROUGHBRED,
        coverage=Coverage.COMPLETE, official_starters=None, currency="EUR", weather=sky,
        claiming_price=float(min(claim)) if claim else None, restrictions=", ".join(extra) or None,
        source_url=URL, track_country="FRA", surface=_surface(c, trot),
        distance_yards=round(metres * METRE) if metres else None, going=_going(c), race_class=label,
        class_level=level, purse=c.get("montantTotalOffert") or c.get("montantPrix"),
        first_prize=c.get("montantOffert1er"),
        status=RaceStatus.CANCELLED if cancelled else RaceStatus.OFFICIAL if done else RaceStatus.SCHEDULED,
        result_known_at=settled if done else None, result_known_at_imputed=True, payouts=paid,
        pool_reach=REACH.get(meeting.get("audience")),
        pool_totals=[PoolTotalRecord("win_paid", won, True, settled, "EUR")] if won else [],
    )  # fmt: skip


class PmuHistoryProvider(RaceProvider):
    key = "pmu_history"
    name = "French racing archive (PMU records, unofficial copy)"
    capabilities = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
    licence = Licence(
        status=LicenceStatus.CAUTION,
        summary=(
            "A third party's public copy of PMU records. The publisher states no licence terms, so use rests on the "
            "platform owner's statement of 28 December 2026 that every data provider has authorised use."
        ),
        terms_url=URL,
        may_redistribute=False,
        may_use_commercially=None,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, file: Path | None = None) -> None:
        super().__init__()
        self.file = file or folder() / "records.sqlite"

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        if not self.file.exists():
            raise FileNotFoundError(f"{self.file} is missing. Run `fp load-france <raw.tar.gz>` first.")
        self.files.append((f"{URL}/blob/main/data/source/raw.tar.gz", self.file))
        lo = f"{(since - timedelta(days=1)).astimezone(PARIS):%Y-%m-%d}" if since else "0"
        hi = f"{until.astimezone(PARIS):%Y-%m-%d}" if until else "9"
        con = sqlite3.connect(f"file:{self.file}?mode=ro", uri=True)
        try:
            days = con.execute(
                "SELECT key, body FROM records WHERE kind = 'programmes' AND key BETWEEN ? AND ? ORDER BY key", (lo, hi)
            )
            for key, body in days:
                for race in self._day(con, date.fromisoformat(key), json.loads(zlib.decompress(body))):
                    if (since is None or race.post_time >= since) and (until is None or race.post_time < until):
                        yield race
        finally:
            con.close()
        self.note(
            "timestamps_estimated", "info",
            "Odds carry real timestamps. Card, scratch and result times are estimated: a day before, an hour before, "
            "and 20 minutes after.",
        )  # fmt: skip
        self.note(
            "times_missing", "info",
            "Only trotters have finishing times. Gallop and jumps races have finishing orders but no times per horse, "
            "so they get no speed figure.",
        )  # fmt: skip

    def _day(self, con: sqlite3.Connection, day: date, programme: dict) -> Iterator[RaceRecord]:
        def get(kind: str, key: str):
            row = con.execute("SELECT body FROM records WHERE kind = ? AND key = ?", (kind, key)).fetchone()
            return json.loads(zlib.decompress(row[0])) if row else None

        races = []
        for meeting in programme["programme"]["reunions"]:
            if (meeting.get("pays") or {}).get("code") != "FRA":
                continue
            for c in meeting["courses"]:
                key = f"{day}_R{meeting['numOfficiel']}_C{c['numOrdre']}"
                people = get("participants", key)
                race = people and build_race(day, meeting, c, people["participants"], get("rapports", key) or [])
                if race:
                    races.append(race)
        yield from sorted(races, key=lambda r: r.post_time)
