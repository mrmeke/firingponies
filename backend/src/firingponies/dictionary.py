"""The data dictionary. Types and rules come from the schema, so only the meanings are written here."""

from __future__ import annotations

from .exports import TABLES
from .orm import Base

# A name means the same everywhere unless "table.name" says otherwise.
MEANING = {
    "id": "Row number inside this database",
    "provider": "Which source the row came from. See the source register",
    "external_id": "The source's own identifier, or one built from the date, course and time",
    "name": "Name as the source writes it",
    "country": "Three-letter country code",
    "latitude": "Degrees north",
    "longitude": "Degrees east",
    "timezone": "Local time zone",
    "anonymised": "The source hides the real name",
    "track_id": "The track",
    "meeting_date": "Local date of the meeting",
    "weather": "Weather as the source describes it",
    "meeting_id": "The meeting: one track on one day",
    "race_date": "Local date of the race",
    "race_number": "Number on the card",
    "post_time": "Scheduled start, stored in UTC",
    "timezone_uncertain": "The source does not make the hour certain, so results count as known only the next day",
    "actual_start": "When the race really started, where given",
    "breed": "thoroughbred, trotter, pony, arabian or as the source says",
    "discipline": "thoroughbred (flat), quarter_horse, harness, pony, jumps, arabian or other. Never mixed in a model",
    "coverage": "complete: every starter is stored. top_finishers: only the first few. unverified: cannot be proved",
    "data_sources.coverage": "Places the source covers",
    "official_starters": "Number that ran, as the source states it. Used to prove a field is complete",
    "surface": "turf, dirt or all-weather",
    "distance_yards": "Race distance in yards. One metre is 1.0936 yards",
    "sectionals.distance_yards": "Distance run at this point, from the start",
    "going": "Track condition in the source's words, put into English",
    "race_class": "Class or condition of the race",
    "class_level": "Class as a number, higher is better. Comparable only within one source",
    "purse": "Total prize money, in the stated currency",
    "first_prize": "Winner's prize, in the stated currency",
    "currency": "Currency of the amounts",
    "claiming_price": "Lowest price at which a runner could be claimed",
    "restrictions": "Who may run: age, sex, rating band and so on",
    "pool_reach": "Where bets on the race are taken: national, regional or local. Local pools can be tiny",
    "data_sources.restrictions": "Limits on access or use",
    "source_url": "Where the row can be checked",
    "status": "scheduled, official or cancelled",
    "entries.status": "entered or scratched",
    "data_sources.status": "loaded, ready, needs_key, needs_export, not_loaded or rejected",
    "known_at": "When this fact became public. Nothing is used in a forecast before this time",
    "known_at_imputed": "True when that time is our estimate, because the source gives none",
    "sire": "Father", "dam": "Mother", "damsire": "Mother's father", "birth_year": "Year of birth",
    "role": "jockey, trainer or owner. Trotting drivers count as jockeys",
    "race_id": "The race", "horse_id": "The horse", "jockey_id": "Rider or driver", "trainer_id": "Trainer",
    "owner_id": "Owner", "entry_id": "One horse in one race",
    "program_number": "Number worn, as text because some are like 1A",
    "post_position": "Start position. In French trotting it is often absent",
    "age": "Age in years on the day",
    "sex": "Source's letter: G gelding, F filly, M mare, C colt, H horse, R ridgling. "
    "Some sources use F and C for any age",
    "weight_lbs": "Weight carried, in pounds",
    "official_rating": "The racing authority's own rating. Not comparable between countries",
    "body_weight_kg": "The horse's own weight on the day",
    "body_weight_change_kg": "Change in that weight since the last race",
    "own_distance_yards": "Set only when this runner started from a different mark, as in trotting",
    "medication": "Declared medication", "equipment": "Declared equipment",
    "scratched_at": "When it was withdrawn. Empty if it ran",
    "finish_position": "Official position. Empty if it did not finish: see outcome",
    "finish_time_s": "This runner's own time in seconds. Never copied from the winner",
    "beaten_lengths": "Lengths behind the winner",
    "dead_heat": "Shared the position",
    "outcome": "Why there is no position: fell, pulled_up, broke_gait, disqualified and so on",
    "call_index": "Order of the timing point", "elapsed_s": "Seconds from the start to this point",
    "position": "Place in the field at this point",
    "kind": "morning_line: forecast. indicative: real price before the race. final: price at the off or paid",
    "decimal_odds": "Total return for a stake of 1. A price of 4.0 is 3 to 1",
    "captured_at": "When the price or pool was read",
    "captured_at_imputed": "True when that time is our estimate",
    "pool_type": "win, place, show, quinella, exacta, trio, trifecta. "
    "Place means the first two in the US and usually three elsewhere",
    "amount": "Money in the pool", "is_final": "True for the pool after betting closed",
    "pool_name": "Name of the pool",
    "combination": "Winning number or numbers. Ordered pools keep finishing order",
    "return_per_unit": "Official payout for a stake of 1, stake included",
    "field": "What changed", "old_value": "Value before", "new_value": "Value after",
    "source": "Where it came from",
    "value": "The rating", "track_variants.value": "Points faster (positive) or slower than normal that day",
    "std_error": "Uncertainty of the value, one standard error",
    "races": "Races behind the estimate", "method": "Version of the formula. See docs/09-ratings.md",
    "stage": "performance: after the run. prerace: what earlier runs implied. Only prerace may forecast",
    "metric": "Which rating", "sample_size": "Number of runs behind it. Never zero",
    "published_before_race": "Whether the published rating existed before the race",
    "notes": "Remarks from the source",
    "race_name": "Name of the race", "race_year": "Year only, because the source gives no date",
    "track_name": "Track", "horse_name": "Horse", "jockey": "Jockey", "trainer": "Trainer",
    "url": "Address", "source_is_official": "Comes from a racing authority or track",
    "title": "Headline", "summary": "Short summary. Articles are never stored",
    "published_at": "When the source published it", "fetched_at": "When we read it",
    "news_item_id": "The news item", "category": "injury, jockey_change, scratch and so on",
    "subject": "Who or what the claim is about", "polarity": "1 says it is so, -1 denies it",
    "verification": "official, reported or rumor", "evidence": "The words the claim rests on",
    "conflicts_with": "Other claims that say the opposite",
    "model_run_id": "The model that made the forecast", "as_of": "Moment the forecast was made",
    "p_win": "Estimated chance of winning. Adds to 1 in each race",
    "p_win_low": "Lower end of the 90% range", "p_win_high": "Upper end of the 90% range",
    "p_place": "Estimated chance of the first two", "p_show": "Estimated chance of the first three",
    "components": "What each model said", "factors": "What moved the forecast most",
    "created_at": "When it was run", "dataset_fingerprint": "Hash of the exact data used",
    "config": "Settings of the test", "model_metrics": "Accuracy measures", "strategies": "Simulated betting results",
    "warnings": "What to keep in mind when reading it",
    "key": "Short name of the source", "licence": "What the source allows", "disciplines": "Kinds of racing",
    "dates": "Period available", "fields": "What it contains", "update_frequency": "How often it changes",
    "cost": "Price", "reliability": "1 poor to 5 the racing authority itself", "reliability_reason": "Why",
    "status_detail": "What is left to do", "authorisation": "Who says the data may be used",
    "detected_at": "When the problem was first seen", "check_name": "Which check failed",
    "severity": "critical, warning or info", "affected": "Number of rows or races", "detail": "Explanation",
    "resolved_at": "When it stopped", "location": "Where the file came from",
    "sha256": "Hash of the exact file", "bytes": "Size", "stored_as": "Path inside the data folder",
}  # fmt: skip


def meaning(table: str, column: str) -> str:
    return MEANING.get(f"{table}.{column}") or MEANING[column]


def render() -> str:
    out = [
        "# 13. Data dictionary",
        "",
        "Written by `fp dictionary` from the database schema. The CSV, Parquet and DuckDB exports use the same tables.",
        "",
        "Start with `runners`, which exists only in the exports: one row per horse per race with everything joined.",
        "",
        "An empty value means the source did not give it. Nothing is filled in.",
    ]
    for name in TABLES:
        table = Base.metadata.tables[name]
        mapper = next(m for m in Base.registry.mappers if m.local_table is table)
        doc = (mapper.class_.__doc__ or "").strip().split("\n\n")[0].replace("\n    ", " ")
        out += ["", f"## {name}", ""]
        if doc and not doc.startswith(f"{mapper.class_.__name__}("):
            out += [doc, ""]
        out += ["| Column | Type | Can be empty | Meaning |", "|---|---|---|---|"]
        for c in table.columns:
            kind = "choice" if hasattr(c.type, "enums") else str(c.type).lower().split("(")[0]
            kind = {"varchar": "text", "float": "number", "integer": "whole number", "bigint": "whole number",
                    "timestamp": "time", "datetime": "time", "jsonb": "json"}.get(kind, kind)  # fmt: skip
            out.append(f"| `{c.name}` | {kind} | {'yes' if c.nullable else 'no'} | {meaning(name, c.name)} |")
    return "\n".join(out) + "\n"
