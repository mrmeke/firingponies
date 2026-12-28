"""French and world archives. Every record here is invented; only its shape matches the source."""

import json
import sqlite3
import zlib
from datetime import UTC, date, datetime, timedelta

import duckdb
import pytest
from sqlalchemy import select

from firingponies.ingest.service import field_is_complete, ingest_races
from firingponies.orm import Discipline, Entry, OddsKind, PoolType, Race, RaceStatus, RawDocument
from firingponies.providers import pmu_history, world_results
from firingponies.providers.pmu_history import PmuHistoryProvider
from firingponies.providers.world_results import WorldResultsProvider, off_time, place, price, yards

START = datetime(2025, 5, 14, 12, 0, tzinfo=UTC)


def ms(t):
    return int(t.timestamp() * 1000)


def horse(n, **kw):
    price_at = START - timedelta(minutes=30)
    return {
        "nom": f"HORSE {n}", "nomPere": "SIRE", "nomMere": f"DAM {n}", "numPmu": n, "age": 5, "sexe": "HONGRES",
        "race": "TROTTEUR FRANCAIS", "statut": "PARTANT", "driver": f"D{n}", "entraineur": "T", "proprietaire": "O",
        "ordreArrivee": n, "tempsObtenu": 200_000 + n * 500, "handicapDistance": 2700, "gainsCarriere": 999,
        "musique": "1a1a1a", "dernierRapportReference": {"rapport": 3.0 + n, "dateRapport": ms(price_at)},
        "dernierRapportDirect": {"rapport": 4.0 + n, "dateRapport": ms(START - timedelta(minutes=2))},
    } | kw  # fmt: skip


COURSE = {
    "numOrdre": 3, "heureDepart": ms(START), "distance": 2700, "distanceUnit": "METRE", "specialite": "TROT_ATTELE",
    "categorieParticularite": "GROUPE_II", "statut": "FIN_COURSE", "categorieStatut": "ARRIVEE",
    "montantTotalOffert": 50000, "montantOffert1er": 22500,
}  # fmt: skip
MEETING = {"numOfficiel": 1, "hippodrome": {"code": "ZZZ", "libelleCourt": "TESTVILLE"}, "pays": {"code": "FRA"}}
PAYOUTS = [
    {"typePari": "SIMPLE_GAGNANT", "rapports": [{"combinaison": "1", "dividendePourUnEuro": 520}]},
    {"typePari": "COUPLE_ORDRE", "rapports": [{"combinaison": "2-1", "dividendePourUnEuro": 3000}]},
    {"typePari": "TRIO", "rapports": [{"combinaison": "3-1-2", "dividendePourUnEuro": 4000}]},
    {"typePari": "SIMPLE_PLACE", "rembourse": True, "rapports": [{"combinaison": "1", "dividendePourUnEuro": 100}]},
]


def french(runners=None, **course):
    runners = runners or [horse(n) for n in range(1, 7)]
    return pmu_history.build_race(date(2025, 5, 14), MEETING, COURSE | course, runners, PAYOUTS)


def test_french_win_pool_is_worked_out_from_winning_tickets(monkeypatch):
    pool = {"typePari": "SIMPLE_GAGNANT", "miseBase": 200, "rapports": [
        {"combinaison": "1", "dividendePourUnEuro": 520, "dividendePourUneMiseDeBase": 1040, "nombreGagnants": 48.5},
    ]}  # fmt: skip
    paid = pmu_history.win_paid
    assert paid([pool]) == 504.4  # 48.5 stakes of two euros, each returning 10.40
    assert paid([pool | {"rembourse": True}]) is None and paid(PAYOUTS) is None
    monkeypatch.setitem(MEETING, "audience", "LOCAL")
    monkeypatch.setitem(globals(), "PAYOUTS", [pool])
    r = french()
    assert r.pool_reach == "local" and [(t.pool_name, t.amount) for t in r.pool_totals] == [("win_paid", 504.4)]


def test_french_prices_keep_the_time_they_were_read():
    r = french()
    early, final = r.runners[0].odds
    assert (early.kind, early.decimal_odds, early.captured_at) == (
        OddsKind.INDICATIVE, 4.0, START - timedelta(minutes=30),
    )  # fmt: skip
    assert not early.captured_at_imputed and final.kind is OddsKind.FINAL


def test_a_reference_price_read_after_the_start_is_not_an_early_price():
    late = {"rapport": 2.0, "dateRapport": ms(START + timedelta(minutes=1))}
    r = french([horse(1, dernierRapportReference=late), horse(2)])
    assert [o.kind for o in r.runners[0].odds] == [OddsKind.FINAL]


def test_french_payouts_scratches_and_disqualified_trotters():
    r = french(
        [horse(1), horse(2), horse(3), horse(4, statut="NON_PARTANT", ordreArrivee=None),
         horse(5, incident="DISQUALIFIE_POUR_ALLURE_IRREGULIERE", ordreArrivee=None)]
    )  # fmt: skip
    assert field_is_complete(r) and r.discipline is Discipline.HARNESS and r.breed == "trotter"
    assert {(p.pool_type, p.combination, p.return_per_unit) for p in r.payouts} == {
        (PoolType.WIN, "1", 5.2), (PoolType.EXACTA, "2-1", 30.0), (PoolType.TRIO, "1-2-3", 40.0),
    }  # fmt: skip
    scratched, broke = r.runners[3], r.runners[4]
    assert scratched.scratched_at and not scratched.odds and not scratched.has_result
    assert broke.has_result and broke.outcome == "broke_gait"
    assert broke.finish_position is None and broke.finish_time_s is None


def test_a_trotter_starting_behind_the_others_keeps_its_own_distance():
    r = french([horse(1), horse(2, handicapDistance=2725)])
    assert r.runners[0].own_distance_yards is None
    assert r.runners[1].own_distance_yards == round(2725 * 1.0936133)


def test_career_totals_and_form_strings_are_never_stored():
    text = repr(french())
    assert "999" not in text and "1a1a1a" not in text


def test_gallopers_have_no_invented_times():
    r = french([horse(n, race="PUR-SANG", handicapPoids=570) for n in range(1, 4)], specialite="PLAT")
    assert r.discipline is Discipline.THOROUGHBRED and r.runners[0].weight_lbs == pytest.approx(125.7, abs=0.1)
    assert all(h.finish_time_s is None for h in r.runners)


def test_a_race_without_a_winner_has_no_results_or_final_prices():
    r = french([horse(n, ordreArrivee=None) for n in range(1, 4)])
    assert r.status is RaceStatus.SCHEDULED and not r.payouts
    assert all(not h.has_result and all(o.kind is OddsKind.INDICATIVE for o in h.odds) for h in r.runners)


def test_french_archive_loads_and_records_where_it_came_from(s, monkeypatch):
    f = pmu_history.folder() / "test.sqlite"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.unlink(missing_ok=True)
    con = sqlite3.connect(f)
    con.execute("CREATE TABLE records (kind TEXT, key TEXT, body BLOB)")
    abroad = {**MEETING, "numOfficiel": 2, "pays": {"code": "BEL"}, "courses": [COURSE]}
    day = {"programme": {"reunions": [{**MEETING, "courses": [COURSE]}, abroad]}}
    people = {"participants": [horse(n) for n in range(1, 7)]}
    for kind, key, body in (
        ("programmes", "2025-05-14", day), ("participants", "2025-05-14_R1_C3", people),
        ("participants", "2025-05-14_R2_C3", people), ("rapports", "2025-05-14_R1_C3", PAYOUTS),
    ):  # fmt: skip
        con.execute("INSERT INTO records VALUES (?, ?, ?)", (kind, key, zlib.compress(json.dumps(body).encode())))
    con.commit(), con.close()
    assert ingest_races(s, PmuHistoryProvider(f)) == 1  # the Belgian meeting is left out
    race = s.scalar(select(Race).where(Race.provider == "pmu_history"))
    assert race.external_id == "2025-05-14_R1_C3" and len(race.entries) == 6
    doc = s.scalar(select(RawDocument).where(RawDocument.provider == "pmu_history"))
    assert doc.stored_as.endswith("test.sqlite") and len(doc.sha256) == 64
    f.unlink()


# --- world results -------------------------------------------------------------------------------


def test_reading_british_notation():
    assert (yards("2m1½f"), yards("6f"), yards("1m"), yards("2m½f"), yards("")) == (3850, 1320, 1760, 3630, None)
    assert price("9/4F") == 3.25 and price("EvensF") == 2 and price("168/10") == pytest.approx(17.8)
    assert price(None) is None
    assert place("Dundalk (AW) (IRE)") == ("Dundalk", "IRE", True)
    assert place("Wexford (RH) (IRE)") == ("Wexford", "IRE", False)
    assert place("York") == ("York", "", False)


def test_off_times_are_read_as_afternoon_and_converted_from_british_time():
    assert off_time(date(2025, 7, 1), "2:30", True) == datetime(2025, 7, 1, 13, 30, tzinfo=UTC)
    assert off_time(date(2025, 12, 1), "12:05", True) == datetime(2025, 12, 1, 12, 5, tzinfo=UTC)
    assert off_time(date(2025, 12, 1), "16:10", True) == datetime(2025, 12, 1, 16, 10, tzinfo=UTC)


def row(n, course="York", **kw):
    return {
        "date": date(2025, 7, 1), "course": course, "race_id": 1, "off": "2:30", "race_name": "Test Stakes (Handicap)",
        "type": "Flat", "class": "Class 2", "pattern": None, "rating_band": "0-105", "age_band": "3yo+",
        "sex_rest": None, "dist": "6f", "going": "Good", "ran": 3, "num": float(n), "pos": str(n), "draw": float(n),
        "ovr_btn": "0", "horse": f"Horse {n} (GB)", "age": 4, "sex": "G", "wgt": "9-1", "hg": None, "time": "1:12.50",
        "sp": "2/1", "jockey": "J", "trainer": "T", "prize": "1000" if n == 1 else None, "or": "90", "sire": "S",
        "dam": f"D{n}", "damsire": "DS", "owner": "O",
    } | kw  # fmt: skip


def test_abroad_nothing_from_the_day_is_known_until_the_day_is_over():
    home = world_results.build_race([row(n) for n in (1, 2, 3)])
    away = world_results.build_race([row(n, "Saratoga (USA)", race_name="Stakes (Dirt)") for n in (1, 2, 3)])
    assert home.result_known_at - home.post_time == timedelta(minutes=15) and not home.timezone_uncertain
    assert away.timezone_uncertain and away.result_known_at.date() == date(2025, 7, 2)
    assert (away.track_country, away.surface, home.surface) == ("USA", "dirt", "turf")


def test_french_and_korean_races_are_left_to_their_own_sources():
    assert world_results.build_race([row(1, "Auteuil (FR)")]) is None
    assert world_results.build_race([row(1, "Seoul (KOR)")]) is None


def test_a_missing_runner_means_the_field_is_not_complete():
    r = world_results.build_race([row(1), row(2)])  # the source says three ran
    assert not field_is_complete(r)
    assert field_is_complete(world_results.build_race([row(1), row(2), row(3, pos="PU", time="-", ovr_btn="-")]))


def test_after_the_country_tags_stop_a_course_is_looked_up_never_assumed_british():
    late = date(2025, 11, 1)
    known = {"Sha Tin": {"HK"}, "York": {""}, "Churchill Downs": {"USA"}, "Newcastle": {"", "AUS"}, "Auteuil": {"FR"}}

    def build(course, **kw):
        return world_results.build_race([row(n, course, date=late, race_name="Plate", **kw) for n in (1, 2, 3)], known)

    assert build("Sha Tin").track_country == "HKG" and build("York").track_country == "GBR"
    assert build("Newcastle").track_country == "GBR" and build("Newcastle", **{"class": None}).track_country == "AUS"
    assert build("Auteuil") is None  # French races come from their own source
    assert build("Nowhere Park") is None
    # The all-weather tag is attached to dirt tracks abroad, so it proves nothing there.
    assert (
        build("Churchill Downs (AW)").surface is None and build("Churchill Downs (AW)").track_name == "Churchill Downs"
    )


def test_a_race_number_used_twice_gives_two_races():
    a = world_results.build_race([row(n) for n in (1, 2, 3)])
    b = world_results.build_race([row(n, "Cork (IRE)", date=date(2025, 8, 1)) for n in (1, 2, 3)])
    assert a.race_id != b.race_id


def test_world_file_loads_and_leaves_out_proprietary_ratings(s, tmp_path):
    f = world_results.folder() / "test.parquet"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.unlink(missing_ok=True)
    extra = {"btn": "0", "rpr": "777", "ts": "888", "comment": "SECRET"}
    # The same race number again, at another track on the same day.
    rows = [row(n, course) | extra for course in ("York", "Ascot") for n in (1, 2, 3)]
    con = duckdb.connect()
    cols = ", ".join(f'"{k}" {"DATE" if k == "date" else "BIGINT" if k in ("race_id", "ran", "age") else "DOUBLE" if k in ("num", "draw") else "VARCHAR"}' for k in rows[0])  # fmt: skip  # noqa: E501
    con.execute(f"CREATE TABLE t ({cols})")
    con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(rows[0]))})", [list(r.values()) for r in rows])
    con.execute(f"COPY t TO '{f}' (FORMAT parquet)")
    p = WorldResultsProvider(f)
    races = list(p.fetch_races())
    assert not list(WorldResultsProvider(f, abroad_only=True).fetch_races())
    assert len(races) == 2 and not any(x in repr(races) for x in ("777", "888", "SECRET"))
    assert ingest_races(s, WorldResultsProvider(f)) == 2
    assert len(s.scalars(select(Entry).join(Race).where(Race.provider == "world_results")).all()) == 6
    f.unlink()
