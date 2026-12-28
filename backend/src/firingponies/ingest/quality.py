"""Data-quality checks. Each opens an issue when it fails and closes it when it stops failing."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..clock import now, real_now
from ..orm import DataQualityIssue


@dataclass(frozen=True)
class Check:
    name: str
    severity: str
    sql: str  # returns (provider, affected, example)
    message: str


CHECKS = [
    Check(
        "official_race_without_winner",
        "critical",
        """SELECT r.provider, count(*), min(r.external_id) FROM races r WHERE r.status = 'official'
           AND NOT EXISTS (SELECT 1 FROM entries e JOIN results x ON x.entry_id = e.id
                           WHERE e.race_id = r.id AND x.finish_position = 1) GROUP BY 1""",
        "Official races with no recorded winner. Excluded from modelling.",
    ),
    Check(
        "fact_known_after_post",
        "critical",
        """SELECT r.provider, count(*), min(r.external_id) FROM entries e JOIN races r ON r.id = e.race_id
           WHERE e.known_at > r.post_time GROUP BY 1""",
        "Entries stamped as known after post time. Using them would leak the future.",
    ),
    Check(
        "result_known_before_post",
        "critical",
        """SELECT r.provider, count(*), min(r.external_id) FROM results x JOIN entries e ON e.id = x.entry_id
           JOIN races r ON r.id = e.race_id WHERE x.known_at <= r.post_time GROUP BY 1""",
        "Results stamped as known before the race was run.",
    ),
    Check(
        "incomplete_field",
        "info",
        """SELECT provider, count(*), min(external_id) FROM races WHERE coverage <> 'complete' GROUP BY 1""",
        "Races without a verified complete field. Kept as history, never used for models or backtests.",
    ),
    Check(
        "result_missing",
        "warning",
        """SELECT provider, count(*), min(external_id) FROM races
           WHERE status = 'scheduled' AND post_time < now() - interval '3 days' GROUP BY 1""",
        "Past races whose result never arrived. Excluded from modelling.",
    ),
    Check(
        "implausible_final_book",
        "warning",
        """SELECT provider, count(*), min(external_id) FROM (
             SELECT r.provider, r.external_id, sum(1 / o.decimal_odds) AS book
             FROM races r JOIN entries e ON e.race_id = r.id
             JOIN odds_snapshots o ON o.entry_id = e.id AND o.kind = 'final'
             WHERE e.status = 'entered' AND r.status = 'official' AND r.coverage = 'complete'
             GROUP BY r.id HAVING count(*) >= 5) q
           WHERE book NOT BETWEEN 0.95 AND 1.8 GROUP BY 1""",
        "Final prices whose implied chances sum outside 95% to 180%. Some prices are missing or wrong.",
    ),
    Check(
        "same_race_from_two_sources",
        "warning",
        """SELECT a.provider || ' + ' || b.provider, count(DISTINCT a.id), min(a.external_id)
           FROM races a JOIN races b ON b.race_date = a.race_date AND b.provider > a.provider
           JOIN tracks ta ON ta.id = a.track_id JOIN tracks tb ON tb.id = b.track_id
             AND ta.country IS NOT DISTINCT FROM tb.country
           WHERE (SELECT count(*) FROM entries ea JOIN horses ha ON ha.id = ea.horse_id
                  WHERE ea.race_id = a.id AND lower(ha.name) IN (
                    SELECT lower(hb.name) FROM entries eb JOIN horses hb ON hb.id = eb.horse_id
                    WHERE eb.race_id = b.id)) >= 2
           GROUP BY 1""",
        "The same race seems to come from two sources. Model one source at a time, or it counts twice.",
    ),
    Check(
        "missing_morning_line",
        "warning",
        """SELECT r.provider, count(DISTINCT r.id), min(r.external_id) FROM races r JOIN entries e ON e.race_id = r.id
           WHERE e.status = 'entered' AND r.coverage = 'complete' AND NOT EXISTS (
             SELECT 1 FROM odds_snapshots o WHERE o.entry_id = e.id AND o.kind = 'morning_line')
             AND EXISTS (SELECT 1 FROM odds_snapshots o2 JOIN entries e2 ON e2.id = o2.entry_id
                         WHERE e2.race_id = r.id AND o2.kind = 'morning_line') GROUP BY 1""",
        "Races where some runners have a morning line and at least one does not.",
    ),
    Check(
        "implausible_morning_line_book",
        "warning",
        """SELECT provider, count(*), min(external_id) FROM (
             SELECT r.provider, r.external_id, sum(1 / o.decimal_odds) AS book, count(*) AS n
             FROM races r JOIN entries e ON e.race_id = r.id
             JOIN odds_snapshots o ON o.entry_id = e.id AND o.kind = 'morning_line'
             WHERE e.status = 'entered' GROUP BY r.id) q
           WHERE book NOT BETWEEN 1.0 AND 1.6 GROUP BY 1""",
        "Morning lines whose implied probabilities sum outside 100% to 160%. Often a late scratch.",
    ),
    Check(
        "small_win_pool",
        "info",
        """SELECT provider, count(*), min(external_id) FROM (
             SELECT r.provider, r.external_id, sum(p.amount) AS pool FROM races r JOIN entries e ON e.race_id = r.id
             JOIN pool_snapshots p ON p.entry_id = e.id AND p.pool_type = 'win' AND p.is_final GROUP BY r.id) q
           WHERE pool < 2000 GROUP BY 1""",
        "Final win pools under $2,000. A single modest bet would move these prices.",
    ),
    Check(
        "duplicate_post_position",
        "warning",
        """SELECT provider, count(*), min(external_id) FROM (
             SELECT DISTINCT r.id, r.provider, r.external_id FROM races r JOIN entries e ON e.race_id = r.id
             WHERE e.post_position IS NOT NULL AND e.status = 'entered'
             GROUP BY r.id, e.post_position HAVING count(*) > 1) q GROUP BY 1""",
        "Races where two runners share a post position.",
    ),
    Check(
        "missing_weight",
        "info",
        """SELECT r.provider, count(*), min(r.external_id) FROM entries e JOIN races r ON r.id = e.race_id
           WHERE e.weight_lbs IS NULL AND e.status = 'entered' GROUP BY 1""",
        "Runners with no weight. Treated as average for their race.",
    ),
    Check(
        "imputed_timestamps",
        "info",
        """SELECT provider, count(*), min(external_id) FROM races WHERE known_at_imputed GROUP BY 1""",
        "Races whose availability time is an assumption, because the source gave none.",
    ),
    Check(
        "no_jockey_or_trainer",
        "info",
        """SELECT r.provider, count(*), min(r.external_id) FROM entries e JOIN races r ON r.id = e.race_id
           WHERE e.jockey_id IS NULL AND e.trainer_id IS NULL GROUP BY 1""",
        "Runners with neither jockey nor trainer. Connections cannot inform predictions.",
    ),
]


def run_checks(s: Session) -> dict[str, int]:
    """Refresh open issues. Returns the number of open issues by severity."""
    moment = real_now()
    for c in CHECKS:
        found = {row[0]: (int(row[1]), row[2]) for row in s.execute(text(c.sql))}
        open_issues = {
            i.provider: i
            for i in s.scalars(
                select(DataQualityIssue).where(
                    DataQualityIssue.check_name == c.name, DataQualityIssue.resolved_at.is_(None)
                )
            )
        }
        for provider, (n, example) in found.items():
            detail = f"{c.message} Example race: {example}."
            if issue := open_issues.pop(provider, None):
                issue.affected, issue.detail = n, detail
            else:
                s.add(
                    DataQualityIssue(
                        detected_at=moment,
                        provider=provider,
                        check_name=c.name,
                        severity=c.severity,
                        affected=n,
                        detail=detail,
                    )
                )
        for stale in open_issues.values():
            stale.resolved_at = moment
    _check_freshness(s, moment)
    s.flush()
    rows = s.execute(text("SELECT severity, count(*) FROM data_quality_issues WHERE resolved_at IS NULL GROUP BY 1"))
    return {k: int(v) for k, v in rows}


def _check_freshness(s: Session, moment) -> None:
    """No upcoming races means either no feed is connected or it has stopped."""
    upcoming = s.scalar(text("SELECT count(*) FROM races WHERE post_time > :t"), {"t": now()})
    issue = s.scalar(
        select(DataQualityIssue).where(
            DataQualityIssue.check_name == "no_upcoming_races", DataQualityIssue.resolved_at.is_(None)
        )
    )
    if upcoming and issue:
        issue.resolved_at = moment
    elif not upcoming and not issue:
        s.add(
            DataQualityIssue(
                detected_at=moment,
                provider="platform",
                check_name="no_upcoming_races",
                severity="critical",
                affected=0,
                detail="No race has a post time in the future. Connect a licensed card feed, or use replay mode.",
            )
        )
