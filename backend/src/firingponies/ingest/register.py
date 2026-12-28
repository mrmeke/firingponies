"""The source and licensing register: every source considered, what it allows, and what became of it.

``fp sources`` writes this to the database and to docs/11-source-register.md. Reliability runs from 1 (poor) to
5 (the racing authority itself).
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..orm import DataSource
from .service import _upsert

# Said by the platform owner in this project's working session. No written agreement has been seen.
OWNER = (
    "Platform owner's statement, 28 December 2026: authorised by all data providers. Recorded as stated; no written "
    "agreement has been seen. It does not replace a key, an export or a paywall."
)
RATINGS = "Platform owner's statement, 28 December 2026: holds the rights to these 30 ratings."

STATUSES = {
    "loaded": "in the database",
    "ready": "connector works, nothing loaded",
    "needs_key": "connector written, needs a key",
    "needs_export": "needs files or a feed from the provider",
    "not_loaded": "reachable, not loaded yet",
    "rejected": "must not be used",
}

FIELDS = (
    "key", "name", "url", "licence", "coverage", "disciplines", "dates", "fields", "update_frequency", "cost",
    "restrictions", "reliability", "reliability_reason", "status", "status_detail",
)  # fmt: skip

SOURCES = [
    (
        "kra", "Korea Racing Authority open data (official API)", "https://www.data.go.kr/data/15063979/openapi.do",
        "No restriction on use, as stated on each dataset page",
        "South Korea: Seoul, Jeju, Busan-Gyeongnam, Yeongcheon",
        "thoroughbred, pony", "January 2024 on is the backfill target",
        "cards, results, sectionals, weights, body weights, ratings, confirmed dividends, pool sales, going, profiles",
        "after each race day; cards before", "free",
        "3,000 calls a day per service on a development key. No live odds.",
        5, "The racing authority itself", "needs_key",
        "Client, backfill and tests are written. Nothing downloaded: KRA_API_KEY is not set. See docs/10-korea.md.",
    ),
    (
        "kra_copy", "Public copy of KRA open data", "https://github.com/Purplusnow/horse.koreanblog.xyz",
        "The repository states none. The underlying KRA data is unrestricted.",
        "South Korea: Seoul, Jeju, Busan-Gyeongnam, Yeongcheon", "thoroughbred, pony", "August 2021 to December 2026",
        "cards, results, sectionals, weights, body weights, ratings, win dividends", "irregular", "free",
        "Stand-in until the official download runs, then replaced race by race.",
        4, "Its tables match the original KRA records it includes for 1,258 races, but it is still a copy", "loaded",
        None,
    ),
    (
        "pmu_history", "French racing archive (PMU records, unofficial copy)",
        "https://huggingface.co/datasets/annaelmoussa/horse-racing-france", "Listed as 'other', with no terms given",
        "France, all tracks", "harness, thoroughbred, jumps, arabian", "January 2014 to 5 May 2026",
        "cards, results, trotting times, odds about 30 minutes before the race and at the off, official dividends",
        "none; a fixed archive", "free", "Do not redistribute. Loaded from January 2022.",
        4, "Original PMU records, passed on by a third party", "loaded", None,
    ),
    (
        "world_results", "World racing results, 2015 on (Kaggle)",
        "https://www.kaggle.com/datasets/deltaromeo/horse-racing-results-ukireland-2015-2025",
        "CDLA-Sharing 1.0, as declared by the uploader. Collected from Racing Post, whose own terms restrict reuse.",
        "Britain and Ireland in full; major races in about 30 other countries", "thoroughbred, jumps",
        "January 2015 to December 2026; most other countries end October 2025",
        "cards, results, winner's time, margins, weights, official ratings, starting price", "irregular", "free",
        "Do not redistribute. Racing Post ratings and comments are left out. Loaded from January 2021.",
        3, "Consistent fields and one winner in 99.9% of races, but collected by a third party", "loaded", None,
    ),
    (
        "ohenery", "ohenery R package race data", "https://github.com/shabbychef/ohenery",
        "LGPL-3 for the package. The origin of the data is not stated.", "USA, 64 tracks", "thoroughbred, harness",
        "4 to 25 March 2019", "fields, morning line, final win, place and show pools, first three", "none", "free",
        "Research only. Not committed to the repository.",
        3, "Pools add up, but the package says of its source: 'Don't ask'", "loaded", None,
    ),
    (
        "triple_crown", "US Triple Crown races 2024 to 2026 (supplied by the owner)", None, "CC BY-SA 4.0 (Wikipedia)",
        "USA: Churchill Downs, Pimlico, Saratoga", "thoroughbred", "2024 to 2026", "full results, odds, payouts",
        "yearly", "free", "Attribution and share-alike", 4, "Complete fields; payouts match odds in all nine races",
        "loaded", None,
    ),
    (
        "regional_index", "Regional stakes pack (supplied by the owner)", None, "CC BY-SA 4.0 (Wikipedia)",
        "USA, Canada, Japan, Britain, Ireland, UAE, France, Saudi Arabia", "thoroughbred", "2024 to 2026",
        "winners or first few finishers only", "none", "free",
        "Incomplete fields. Kept as history, never used to train or bet.",
        2, "125 races with top finishers only and 54 with a winner and a year", "loaded", None,
    ),
    (
        "supplied_ratings", "30 Beyer, Equibase and Brisnet ratings (supplied by the owner)", None,
        "Proprietary to each publisher", "USA: Triple Crown runners", "thoroughbred", "2024 to 2026", "speed ratings",
        "none", "supplied", "Shown for reference. Never a model input.", 4, "Published figures", "loaded", None,
    ),
    (
        "csv_bundle", "Your own CSV files", None, "Whatever your licence says", "any", "any", "any",
        "see docs/08-csv-format.md", "on demand", "none", "You vouch for the rights", None, None, "ready", None,
    ),
    (
        "nws", "US National Weather Service", "https://www.weather.gov/documentation/services-web-api",
        "Open data, free for any purpose", "USA", "any", "forecast only", "hourly forecast at the track", "hourly",
        "free", "Undisclosed rate limit", 5, "Government service", "ready",
        "Runs when an upcoming US race is loaded. None is.",
    ),
    (
        "rss", "Racing news feeds", None, "Set by each publisher", "any", "any", "recent items",
        "headline, short summary, link, time published", "every 15 minutes", "free",
        "Headline and link only, never the article", 3, "Depends on the publisher; each claim is labelled", "ready",
        "No feed is switched on. You choose feeds after reading their terms.",
    ),
    (
        "equibase", "Equibase", "https://www.equibase.com/about/terms.cfm", "Commercial. Terms bar automated access.",
        "USA and Canada, every track", "thoroughbred, quarter horse, arabian", "many years; not confirmed",
        "entries, results, charts, sectionals",
        "daily", "paid", "Needs a data feed or an export", 5, "Official US records", "needs_export",
        "The best source for the regional US tracks. Ask for an authorised feed or export and load it as CSV.",
    ),
    (
        "equibase_2023", "Equibase 2023 research dataset",
        "https://www.bloodhorse.com/horse-racing/articles/275557/equibase-announces-availability-of-dataset-for-research",
        "For research and development; full terms not seen", "USA and Canada, every track", "thoroughbred", "2023",
        "past performances and result charts for a full year", "none", "free after registration",
        "You must register", 5, "Official US records", "needs_export",
        "The best free step for US data. Whether it is still offered is not confirmed.",
    ),
    (
        "drf", "Daily Racing Form", "https://www.drf.com", "Subscriber agreement, not read", "USA and Canada",
        "thoroughbred", "current", "past performances, Beyer figures", "daily", "paid", "Needs an agreement or export",
        4, "Licensed publisher", "needs_export", None,
    ),
    (
        "racing_api", "The Racing API", "https://www.theracingapi.com", "Commercial terms, not read",
        "Britain, Ireland, Hong Kong; some North America", "thoroughbred, jumps", "current plus history",
        "cards, results, odds", "daily", "free tier reported, paid tiers", "Needs an account",
        3, "Commercial aggregator; not tested", "needs_key", "No connector until its specification has been read.",
    ),
    (
        "nar_japan", "NAR Japan (keiba.go.jp)", "https://www.keiba.go.jp", "Site terms",
        "Japan, regional tracks", "thoroughbred", "current plus history", "cards, results, odds", "daily", "free",
        "The site asks robots not to fetch its download pages", 5, "Racing authority", "needs_export",
        "Files you download by hand can be loaded as CSV.",
    ),
    (
        "racing_queensland", "Racing Queensland open data", "https://www.racingqueensland.com.au",
        "Not confirmed", "Australia: Queensland", "thoroughbred, harness", "not confirmed",
        "results", "not confirmed", "free", None, 5, "Racing authority", "not_loaded",
        "The published open-data page returned 'not found'. The current address is still to be found.",
    ),
    (
        "betfair_anz", "Betfair Australia and New Zealand data", "https://github.com/betfair-datascientists",
        "Published by Betfair for modelling; terms to be read", "Australia, New Zealand", "thoroughbred, harness",
        "several years", "exchange prices, results", "periodic", "free",
        "Exchange prices, not pool dividends", 4, "Published by the exchange", "not_loaded", None,
    ),
    (
        "hk_scrape", "Hong Kong results on GitHub", "https://github.com/sleepingarhat/tianxi-racing",
        "No data licence. Collected from the Hong Kong Jockey Club website.", "Hong Kong", "thoroughbred",
        "several years", "results, sectionals, dividends", "irregular", "free",
        "A software licence would not cover this data", 3, "Collected by a third party", "not_loaded",
        "Hong Kong races are covered in part by world_results.",
    ),
    (
        "hk_sg_history", "Hong Kong 1979 to 2018 and Singapore 2002 to 2018",
        "https://github.com/eprochasson/horserace_data", "No data licence found", "Hong Kong, Singapore",
        "thoroughbred", "1979 to 2018", "results", "none", "free", "Origin not stated",
        3, "Collected by a third party", "not_loaded", "Singapore racing ended in October 2024.",
    ),
    (
        "vic_harness", "Victorian harness racing open data", "https://github.com/bamboostack/au-racing-open-data",
        "ODC-BY, as declared by its author", "Australia: Victoria", "harness", "recent years", "results", "irregular",
        "free", "Attribution", 3, "Third-party collection", "not_loaded", None,
    ),
    (
        "sweden_trot", "Swedish trotting on GitHub", "https://github.com/jojo-swe/trav-mvp",
        "Warns that bulk collection breaks the source's terms", "Sweden", "harness", "recent years",
        "cards, results, odds", "irregular", "free", "Bulk collection is barred at source", 3,
        "Third-party collection", "rejected", "Would need an export from the Swedish operator.",
    ),
    (
        "hippique_lab", "hippique-lab-data", "https://github.com/fabiensalmon-prog/hippique-lab-data",
        "Marked private; republication forbidden", "France", "all", "recent years", "cards, results, odds", "daily",
        "free", "The author forbids reuse", 3, "Third-party collection", "rejected", "pmu_history covers France.",
    ),
    (
        "betting_sites", "FanDuel Racing, TVG, TwinSpires, NYRA websites", "https://fanduel.com/trust",
        "FanDuel bars unauthorised scripts; the others were not read", "USA", "thoroughbred, harness", "current",
        "live odds, cards", "live", "account", "Automated access barred or unknown", 4, "Operators' own data",
        "needs_export", "No authorised live odds feed is connected, so live odds are unavailable.",
    ),
]  # fmt: skip


def rows() -> list[dict]:
    out = []
    for source in SOURCES:
        row = dict(zip(FIELDS, source, strict=True))
        if row["status"] not in STATUSES:
            raise ValueError(f"{row['key']}: unknown status {row['status']}")
        row["authorisation"] = RATINGS if row["key"] == "supplied_ratings" else OWNER
        if row["status"] == "rejected":
            row["authorisation"] = None  # the source's own terms say no, so a general statement is not enough
        out.append(row)
    return out


def store(s: Session) -> int:
    data = rows()
    _upsert(s, DataSource, data, ["key"])
    return len(data)


def render(s: Session) -> str:
    """The register as a page, with what each source has really put in the database."""
    held = {
        r.provider: r
        for r in s.execute(
            text(
                """SELECT CASE WHEN r.provider = 'kra' AND NOT EXISTS (
                            SELECT 1 FROM raw_documents d WHERE d.provider = 'kra') THEN 'kra_copy' ELSE r.provider END
                          AS provider, count(*) AS races, min(race_date) AS first, max(race_date) AS last
                   FROM races r GROUP BY 1"""
            )
        )
    }
    out = [
        "# 11. Source and licensing register",
        "",
        "Written by `fp sources`. Edit `backend/src/firingponies/ingest/register.py`, not this page.",
        "",
        f"**Authorisation.** {OWNER} It is recorded against every source except those whose own terms refuse reuse.",
        "",
        "Reliability runs from 1 (poor) to 5 (the racing authority itself).",
        "",
        "| Source | Covers | Reliability | Races held | Status |",
        "|---|---|---:|---:|---|",
    ]
    for r in rows():
        h = held.get(r["key"])
        out.append(
            f"| [{r['name']}](#{r['key']}) | {r['coverage']} | {r['reliability'] or 'n/a'} | "
            f"{f'{h.races:,}' if h else '0'} | {STATUSES[r['status']]} |"
        )
    labels = {
        "url": "Address", "licence": "Licence", "coverage": "Places", "disciplines": "Racing",
        "dates": "Dates available",
        "fields": "Fields", "update_frequency": "Updated", "cost": "Cost", "restrictions": "Restrictions",
    }  # fmt: skip
    for r in rows():
        out += ["", f'<a id="{r["key"]}"></a>', "", f"## {r['name']}", ""]
        out += [f"- **{label}**: {r[k]}" for k, label in labels.items() if r[k]]
        if r["reliability"]:
            out.append(f"- **Reliability**: {r['reliability']} of 5. {r['reliability_reason']}")
        h = held.get(r["key"])
        state = STATUSES[r["status"]].capitalize()
        state += f": {h.races:,} races, {h.first} to {h.last}" if h else ""
        out.append(f"- **Status**: {state}." + (f" {r['status_detail']}" if r["status_detail"] else ""))
        if r["authorisation"] is None:
            out.append("- **Authorisation**: not claimed, because the source itself refuses reuse")
        elif r["authorisation"] is RATINGS:
            out.append(f"- **Authorisation**: {RATINGS}")
    return "\n".join(out) + "\n"
