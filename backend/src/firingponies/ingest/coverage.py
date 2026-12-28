"""The data coverage and quality report, worked out from the database each time."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..notice import NOTICE

DONE = "r.status = 'official' AND r.coverage = 'complete'"
NAMES = {
    "USA": "United States", "KOR": "South Korea", "FRA": "France", "GBR": "Great Britain", "IRL": "Ireland",
    "HKG": "Hong Kong", "AUS": "Australia", "ARE": "United Arab Emirates", "JPN": "Japan", "DEU": "Germany",
    "CAN": "Canada", "ZAF": "South Africa", "JEY": "Jersey", "ARG": "Argentina", "ITA": "Italy", "BRA": "Brazil",
    "NZL": "New Zealand", "CHL": "Chile", "SWE": "Sweden", "BHR": "Bahrain", "PER": "Peru", "URY": "Uruguay",
    "QAT": "Qatar", "TUR": "Turkey", "CHE": "Switzerland", "SAU": "Saudi Arabia", "NOR": "Norway", "GGY": "Guernsey",
    "DNK": "Denmark", "ESP": "Spain", "CZE": "Czechia", "CHN": "China", "BEL": "Belgium", "HUN": "Hungary",
    "SGP": "Singapore", "POL": "Poland", "FIN": "Finland",
}  # fmt: skip
ASKED = ("KOR", "JPN", "HKG", "SGP", "AUS", "NZL", "GBR", "IRL", "FRA", "CAN", "ARE", "SAU", "ZAF", "SWE", "NOR", "FIN")
US_TRACKS = (
    "Remington Park", "Will Rogers Downs", "Prairie Meadows", "Canterbury Park", "Fonner Park", "Sunland Park",
    "Zia Park", "SunRay Park", "Turf Paradise", "Turfway Park", "Charles Town", "Mountaineer", "Penn National",
    "Mahoning Valley", "Thistledown", "Belterra Park", "Emerald Downs", "Fair Grounds", "Delaware Park",
    "Colonial Downs", "Horseshoe Indianapolis", "Oaklawn Park",
)  # fmt: skip
ALSO = {"Horseshoe Indianapolis": "indiana grand"}
FIELDS = {
    "Surface": "r.surface", "Distance": "r.distance_yards", "Going": "r.going", "Race class": "r.race_class",
    "Prize money": "coalesce(r.first_prize, r.purse)", "Start position": "e.post_position",
    "Jockey or driver": "e.jockey_id", "Trainer": "e.trainer_id", "Owner": "e.owner_id",
    "Weight carried": "e.weight_lbs",
    "Body weight": "e.body_weight_kg", "Official rating": "e.official_rating", "Age": "e.age", "Sex": "e.sex",
    "Sire": "h.sire", "Finishing position or reason": "coalesce(x.finish_position::text, x.outcome)",
    "Finishing time": "x.finish_time_s", "Sectional times": "sc.n", "Final price": "f.n",
    "Price before the race": "i.n",
    "Morning line": "m.n",
}  # fmt: skip
DUPLICATES = """
SELECT count(DISTINCT a.id) FROM races a JOIN tracks ta ON ta.id = a.track_id
JOIN races b ON b.race_date = a.race_date AND b.provider > a.provider JOIN tracks tb ON tb.id = b.track_id
WHERE a.status = 'official' AND a.coverage = 'complete' AND b.status = 'official' AND b.coverage = 'complete'
  AND ta.country = tb.country AND ta.country NOT IN ('KOR', 'FRA')
  AND (SELECT count(*) FROM entries ea JOIN horses ha ON ha.id = ea.horse_id JOIN entries eb ON eb.race_id = b.id
       JOIN horses hb ON hb.id = eb.horse_id WHERE ea.race_id = a.id AND lower(ha.name) = lower(hb.name)) >= 3
"""  # noqa: S608


def summary(s: Session) -> dict:
    """The headline numbers. The same race from two sources counts once."""
    row = s.execute(
        text(
            f"""SELECT count(DISTINCT r.id) AS races, count(e.id) AS runners, count(DISTINCT t.country) AS countries,
                       count(DISTINCT (t.country, t.name)) AS tracks, min(r.race_date) AS first,
                       max(r.race_date) AS last
                FROM races r JOIN tracks t ON t.id = r.track_id
                LEFT JOIN entries e ON e.race_id = r.id AND e.status = 'entered' WHERE {DONE}"""
        )
    ).one()
    twice = s.scalar(text(DUPLICATES))
    other = s.scalar(text("SELECT count(*) FROM races r WHERE r.status = 'official' AND r.coverage <> 'complete'"))
    return {**row._mapping, "duplicates": twice, "unique_races": row.races - twice, "incomplete": other}


def fields(s: Session) -> list[dict]:
    parts = ", ".join(f'avg((({sql}) IS NOT NULL)::int) AS "{name}"' for name, sql in FIELDS.items())

    def exists(alias: str, kind: str) -> str:
        return (
            f"LEFT JOIN LATERAL (SELECT 1 AS n FROM odds_snapshots o WHERE o.entry_id = e.id AND o.kind = '{kind}' "
            f"LIMIT 1) {alias} ON true "
        )

    q = f"""SELECT r.provider, count(*) AS runners, {parts}
            FROM races r JOIN entries e ON e.race_id = r.id JOIN horses h ON h.id = e.horse_id
            LEFT JOIN results x ON x.entry_id = e.id
            LEFT JOIN LATERAL (SELECT 1 AS n FROM sectionals q WHERE q.entry_id = e.id LIMIT 1) sc ON true
            {exists("f", "final")}{exists("i", "indicative")}{exists("m", "morning_line")}
            WHERE {DONE} AND e.status = 'entered' GROUP BY 1 ORDER BY 2 DESC"""
    return [dict(r._mapping) for r in s.execute(text(q))]


def _table(head: list[str], rows: list[list], right: int = 1) -> list[str]:
    marks = ["---"] * right + ["---:"] * (len(head) - right)
    return [f"| {' | '.join(head)} |", f"|{'|'.join(marks)}|", *[f"| {' | '.join(map(str, r))} |" for r in rows], ""]


def render(s: Session) -> str:
    m = summary(s)
    out = [
        "# 12. Data coverage and quality",
        "",
        "Written by `fp coverage` from the database.",
        "",
        f"- **Verified races with a complete field and an official result**: {m['unique_races']:,}",
        f"- **Runners in them**: {m['runners']:,}",
        f"- **Countries**: {m['countries']}. **Tracks**: {m['tracks']}",
        f"- **Dates**: {m['first']} to {m['last']}",
        f"- **Races held with an incomplete field**: {m['incomplete']:,}, never used to train or bet",
        f"- **Same race from two sources**: {m['duplicates']}, counted once",
        "",
        "A field is complete when the runners stored equal the number that officially ran, with a winner.",
        "",
        "## By source",
        "",
    ]
    q = s.execute(
        text(
            f"""SELECT r.provider, r.discipline, count(DISTINCT r.id), count(e.id), min(r.race_date), max(r.race_date)
                FROM races r LEFT JOIN entries e ON e.race_id = r.id AND e.status = 'entered'
                WHERE {DONE} GROUP BY 1, 2 ORDER BY 3 DESC"""
        )
    )
    rows = [[a, b.replace("_", " "), f"{n:,}", f"{k:,}", lo, hi] for a, b, n, k, lo, hi in q]
    out += _table(["Source", "Racing", "Races", "Runners", "First", "Last"], rows, 2)

    q = s.execute(
        text(
            f"""SELECT t.country, count(*), count(DISTINCT t.name), min(r.race_date), max(r.race_date)
                FROM races r JOIN tracks t ON t.id = r.track_id WHERE {DONE} GROUP BY 1 ORDER BY 2 DESC"""
        )
    )
    held = {c: [f"{n:,}", k, lo, hi] for c, n, k, lo, hi in q}
    out += ["## By country", ""]
    rows = [[NAMES.get(c, c or "Not stated (2019 data, track names hidden)"), *v] for c, v in held.items()]
    rows += [[NAMES[c], 0, 0, "none", "none"] for c in ASKED if c not in held]
    out += _table(["Country", "Races", "Tracks", "First", "Last"], rows)
    out += [
        "Outside Britain, Ireland, France and South Korea these are mostly each country's bigger races, not its full "
        "programme.",
        "",
        "## Priority US tracks",
        "",
    ]
    rows = []
    for track in US_TRACKS:
        plain = track.lower().removesuffix(" park")
        names = [plain, f"{plain} park", ALSO.get(track, plain)]
        n, runners, lo, hi, part = s.execute(
            text(
                f"""SELECT count(DISTINCT r.id) FILTER (WHERE {DONE}), count(e.id) FILTER (WHERE {DONE}),
                           min(r.race_date) FILTER (WHERE {DONE}), max(r.race_date) FILTER (WHERE {DONE}),
                           count(DISTINCT r.id) FILTER (WHERE r.coverage <> 'complete')
                    FROM races r JOIN tracks t ON t.id = r.track_id LEFT JOIN entries e ON e.race_id = r.id
                    WHERE t.country = 'USA' AND lower(t.name) = ANY(:names)"""
            ),
            {"names": names},
        ).one()
        rows.append([track, n, runners, f"{lo} to {hi}" if n else "none", part])
    out += _table(["Track", "Complete races", "Runners", "Dates", "Incomplete races"], rows)
    out += [
        "No free, authorised source has the full programme of these tracks. That needs an Equibase feed or export: see "
        "the source register.",
        "",
        "## How full each field is",
        "",
        "Share of runners with a value, in races with complete fields.",
        "",
    ]
    f = fields(s)
    total = sum(r["runners"] for r in f)
    rows, average = [], []
    for name in FIELDS:
        overall = float(sum(float(r[name]) * r["runners"] for r in f) / total) if total else 0.0
        average.append(overall)
        rows.append([name, f"{overall:.0%}", *[f"{float(r[name]):.0%}" for r in f]])
    rows.append(["**Average**", f"**{sum(average) / len(average):.0%}**",
                 *[f"{sum(float(r[n]) for n in FIELDS) / len(FIELDS):.0%}" for r in f]])  # fmt: skip
    out += _table(["Field", "All", *[r["provider"] for r in f]], rows)
    out += ["## Open quality issues", ""]
    q = s.execute(
        text(
            """SELECT severity, check_name, provider, sum(affected) AS affected, max(detail)
               FROM data_quality_issues WHERE resolved_at IS NULL GROUP BY 1, 2, 3
               ORDER BY array_position(ARRAY['critical', 'warning', 'info'], severity::text), affected DESC"""
        )
    )
    rows = [[a, b.replace("_", " "), c, f"{n:,}", d.replace("|", "/")] for a, b, c, n, d in q]
    out += _table(["Severity", "Check", "Source", "Affected", "Detail"], rows, 5)
    return "\n".join([*out, NOTICE, ""])
