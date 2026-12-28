from __future__ import annotations

import secrets
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .. import __version__
from ..clock import is_replay, now, real_now
from ..config import get_settings
from ..db import get_session
from ..ingest import coverage
from ..notice import NOTICE
from ..orm import (
    AuditLog,
    Backtest,
    DataQualityIssue,
    Entry,
    EntryChange,
    EntryStatus,
    JobRun,
    ModelRun,
    PaperAccount,
    PaperBet,
    PoolType,
    Prediction,
    Race,
    RiskLimit,
)
from ..providers.registry import describe_all
from ..risk import audit, ledger
from . import cache, queries
from .schemas import AccountIn, BetIn, CoolingOffIn, LimitIn, ManualNoticeIn

Db = Annotated[Session, Depends(get_session)]


def require_key(x_api_key: Annotated[str | None, Header()] = None) -> str:
    expected = get_settings().api_key
    if expected and not secrets.compare_digest((x_api_key or "").encode(), expected.encode()):
        raise HTTPException(401, "A valid X-API-Key header is required for changes.")
    return "user"


# Providers that can supply races still to be run. The research files cannot.
LIVE_PROVIDERS = {"csv_bundle", "kra"}

Actor = Annotated[str, Depends(require_key)]


def race_filter(
    country: Annotated[str | None, Query(max_length=3)] = None,
    track_id: int | None = None,
    discipline: str | None = None,
    surface: str | None = None,
    race_class: str | None = None,
    min_yards: Annotated[int | None, Query(ge=0)] = None,
    max_yards: Annotated[int | None, Query(ge=0)] = None,
) -> dict:
    return dict(locals())


Filter = Annotated[dict, Depends(race_filter)]

app = FastAPI(
    title="Firing Ponies",
    version=__version__,
    description=f"Horse-racing research. Paper betting only: there is no way to place a real bet.\n\n{NOTICE}",
)


@app.exception_handler(ledger.RiskRejection)
def _rejected(_request, exc: ledger.RiskRejection):
    return JSONResponse({"detail": str(exc), "code": exc.code}, status_code=409)


@app.get("/health")
def health(s: Db) -> dict:
    s.execute(select(1))
    return {"status": "ok", "database": True, "redis": cache.alive(), "version": __version__}


@app.get("/meta")
def meta(s: Db) -> dict:
    return {
        "now": now().isoformat(),
        "real_now": real_now().isoformat(),
        "replay": is_replay(),
        "mode": "paper",
        "notice": NOTICE,
        "decision_minutes_before_post": get_settings().decision_minutes_before_post,
        "dates": queries.date_range(s),
        "live_card_feed": any(
            p["active"] and "races" in p["capabilities"] and p["key"] in LIVE_PROVIDERS for p in describe_all()
        ),
    }


# --- racing --------------------------------------------------------------------------------------


@app.get("/calendar")
def calendar(s: Db, f: Filter, start: date | None = None, days: Annotated[int, Query(ge=1, le=60)] = 7) -> list[dict]:
    # Race days are filed by local evening, so an American card can sit a UTC day behind the clock.
    first = start or (now() - timedelta(hours=8)).date()
    return queries.calendar(s, first, days, **f)


@app.get("/races")
def races(s: Db, f: Filter, day: date) -> list[dict]:
    return queries.race_list(s, day, **f)


@app.get("/days")
def days(s: Db, f: Filter, day: date) -> dict:
    """The race days either side of this one that match the filters."""
    return queries.nearest_days(s, day, f)


@app.get("/filters")
def filter_options(s: Db) -> dict:
    return cache.cached("filters", 600, lambda: queries.filter_options(s))


@app.get("/races/{race_id}")
def race(s: Db, race_id: int) -> dict:
    if (d := queries.race_detail(s, race_id)) is None:
        raise HTTPException(404, "Race not found, or its card is not public yet.")
    return d


@app.get("/races/{race_id}/odds")
def race_odds(s: Db, race_id: int) -> list[dict]:
    return queries.odds_history(s, race_id)


@app.get("/races/{race_id}/simulation")
def race_simulation(s: Db, race_id: int, n: Annotated[int, Query(ge=1000, le=100_000)] = 20_000) -> dict:
    if (d := queries.simulate_race(s, race_id, n)) is None:
        raise HTTPException(404, "There is no forecast for this race yet.")
    return d


@app.get("/horses")
def horses(s: Db, q: Annotated[str, Query(min_length=2, max_length=60)]) -> list[dict]:
    return queries.search_horses(s, q)


@app.get("/horses/{horse_id}")
def horse(s: Db, horse_id: int) -> dict:
    if (d := queries.horse_detail(s, horse_id)) is None:
        raise HTTPException(404, "Horse not found.")
    return d


@app.get("/people")
def people(
    s: Db,
    role: Literal["jockey", "trainer"] = "jockey",
    country: str | None = None,
    discipline: str | None = None,
    days: Annotated[int, Query(ge=7, le=1500)] = 365,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    key = f"people:{role}:{country}:{discipline}:{days}:{limit}:{now().date()}"
    return cache.cached(key, 900, lambda: queries.people(s, role, country, discipline, days, limit))


@app.get("/market/moves")
def market_moves(s: Db, f: Filter, day: date) -> list[dict]:
    minute = now().replace(second=0, microsecond=0).isoformat()
    return cache.cached(
        f"moves:{day}:{minute}:{sorted(f.items(), key=str)}", 60, lambda: queries.market_moves(s, day, **f)
    )


# --- context -------------------------------------------------------------------------------------


@app.get("/news")
def news(s: Db, category: str | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict:
    return {"feeds_configured": len(get_settings().feeds), "items": queries.news(s, category, limit)}


@app.get("/weather")
def weather(s: Db) -> list[dict]:
    return queries.weather(s)


@app.post("/notices", status_code=201)
def add_notice(s: Db, body: ManualNoticeIn, actor: Actor) -> dict:
    """Record an official notice a person has read. A scratch marks the runner as scratched."""
    race_row = s.get(Race, body.race_id)
    if race_row is None:
        raise HTTPException(404, "Race not found.")
    if body.known_at.tzinfo is None:
        raise HTTPException(422, "known_at needs a UTC offset.")
    old = None
    if body.entry_id is not None:
        entry = s.get(Entry, body.entry_id)
        if entry is None or entry.race_id != body.race_id:
            raise HTTPException(422, "That runner is not in this race.")
        if body.field == "status":
            if body.new_value != "scratched":
                raise HTTPException(422, "The only status change accepted is 'scratched'.")
            old = entry.status.value
            entry.status, entry.scratched_at = EntryStatus.SCRATCHED, body.known_at
        elif body.field in ("equipment", "medication"):
            old = getattr(entry, body.field)
            setattr(entry, body.field, body.new_value)
    elif body.field == "status":
        raise HTTPException(422, "A scratch needs entry_id.")
    change = EntryChange(
        race_id=body.race_id,
        entry_id=body.entry_id,
        field=body.field,
        old_value=old,
        new_value=body.new_value,
        known_at=body.known_at,
        source="manual",
        source_url=str(body.source_url),
    )
    s.add(change)
    s.flush()
    audit.write(s, actor, "notice.add", {"change_id": change.id, **body.model_dump(mode="json")})
    return {"id": change.id}


# --- models and backtests ------------------------------------------------------------------------


@app.get("/models")
def models(s: Db) -> list[dict]:
    return [
        {
            "id": m.id,
            "name": m.name,
            "created_at": m.created_at.isoformat(),
            "train_from": m.train_from.isoformat() if m.train_from else None,
            "train_until": m.train_until.isoformat() if m.train_until else None,
            "fingerprint": m.dataset_fingerprint,
            "config": m.config,
            "metrics": m.metrics,
        }
        for m in s.scalars(select(ModelRun).order_by(ModelRun.id.desc()).limit(20))
    ]


@app.get("/models/{run_id}/monitor")
def model_monitor(s: Db, run_id: int) -> list[dict]:
    """Daily log loss against the morning line, using only results public by the application clock."""
    if s.get(ModelRun, run_id) is None:
        raise HTTPException(404, "Model run not found.")
    from ..ml.monitor import daily_log_loss

    return daily_log_loss(s, run_id, now())


def _named(importance: dict) -> dict:
    from ..features.builder import LABELS

    return {m: [{**x, "label": LABELS.get(x["feature"], x["feature"])} for x in rows] for m, rows in importance.items()}


@app.get("/backtests")
def backtests(s: Db) -> list[dict]:
    return [
        {
            "id": b.id,
            "name": b.name,
            "created_at": b.created_at.isoformat(),
            "fingerprint": b.dataset_fingerprint,
            "config": {**b.config, "importance": _named(b.config.get("importance") or {})},
            "model_metrics": b.model_metrics,
            "strategies": b.strategies,
            "warnings": b.warnings,
            "notice": NOTICE,
        }
        for b in s.scalars(select(Backtest).order_by(Backtest.id.desc()).limit(40))
    ]


@app.get("/backtests/{backtest_id}/bets")
def backtest_bets(s: Db, backtest_id: int, strategy: str, limit: Annotated[int, Query(ge=1, le=1000)] = 200):
    return queries.backtest_bets(s, backtest_id, strategy, limit)


# --- paper ledger and risk -----------------------------------------------------------------------


def _account(s: Session, a: PaperAccount) -> dict:
    cool = ledger.active_cooling_off(s, a.id)
    bets = s.scalars(
        select(PaperBet)
        .where(PaperBet.account_id == a.id)
        .options(
            joinedload(PaperBet.entry).joinedload(Entry.horse),
            joinedload(PaperBet.entry).joinedload(Entry.race).joinedload(Race.track),
        )
        .order_by(PaperBet.id.desc())
    ).all()
    settled = [b for b in bets if b.returned is not None]
    staked = sum(float(b.stake) for b in settled if b.status.value in ("won", "lost"))
    returned = sum(float(b.returned) for b in settled if b.status.value in ("won", "lost"))
    return {
        "id": a.id,
        "name": a.name,
        "starting_bankroll": float(a.starting_bankroll),
        "balance": float(a.balance),
        "open_stakes": sum(float(b.stake) for b in bets if b.status.value == "open"),
        "settled_staked": staked,
        "settled_returned": returned,
        "roi": returned / staked - 1 if staked else None,
        "limits": ledger.current_limits(s, a.id),
        "pending_limits": [_limit(p) for p in ledger.pending_limits(s, a.id)],
        "usage": ledger.usage(s, a.id),
        "cooling_off": {
            "ends_at": cool.ends_at.isoformat(),
            "reason": cool.reason,
            "automatic": cool.automatic,
        }
        if cool
        else None,
        "bets": [
            {
                "id": b.id,
                "race_id": b.entry.race_id,
                "track": b.entry.race.track.name,
                "race_number": b.entry.race.race_number,
                "post_time": b.entry.race.post_time.isoformat(),
                "horse": b.entry.horse.name,
                "pool": b.pool_type.value,
                "stake": float(b.stake),
                "placed_at": b.placed_at.isoformat(),
                "odds_at_placement": b.odds_at_placement,
                "odds_kind": b.odds_kind_at_placement,
                "p_model": b.p_model,
                "status": b.status.value,
                "returned": float(b.returned) if b.returned is not None else None,
                "payout_source": b.payout_source,
            }
            for b in bets[:200]
        ],
    }


def _limit(r: RiskLimit) -> dict:
    return {"kind": r.kind, "amount": float(r.amount), "effective_at": r.effective_at.isoformat()}


def _get_account(s: Session, account_id: int) -> PaperAccount:
    if (a := s.get(PaperAccount, account_id)) is None:
        raise HTTPException(404, "Paper account not found.")
    return a


@app.get("/accounts")
def accounts(s: Db) -> list[dict]:
    return [_account(s, a) for a in s.scalars(select(PaperAccount).order_by(PaperAccount.id))]


@app.post("/accounts", status_code=201)
def create_account(s: Db, body: AccountIn, actor: Actor) -> dict:
    try:
        with s.begin_nested():
            acc = ledger.create_account(s, body.name, body.bankroll, actor)
    except IntegrityError:
        raise HTTPException(409, "An account with that name already exists.") from None
    return _account(s, acc)


@app.post("/accounts/{account_id}/bets", status_code=201)
def place_bet(s: Db, account_id: int, body: BetIn, actor: Actor) -> dict:
    _get_account(s, account_id)
    p = s.scalars(
        select(Prediction)
        .where(Prediction.entry_id == body.entry_id, Prediction.as_of <= now())
        .order_by(Prediction.model_run_id.desc())
        .limit(1)
    ).first()
    chance = getattr(p, f"p_{body.pool}") if p else None
    ledger.place_bet(s, account_id, body.entry_id, PoolType(body.pool), body.stake, actor, chance)
    return _account(s, _get_account(s, account_id))


@app.post("/accounts/{account_id}/limits", status_code=201)
def set_limit(s: Db, account_id: int, body: LimitIn, actor: Actor) -> dict:
    _get_account(s, account_id)
    return _limit(ledger.request_limit(s, account_id, body.kind, body.amount, actor))


@app.post("/accounts/{account_id}/cooling-off", status_code=201)
def cooling_off(s: Db, account_id: int, body: CoolingOffIn, actor: Actor) -> dict:
    _get_account(s, account_id)
    c = ledger.start_cooling_off(s, account_id, timedelta(hours=body.hours), body.reason, actor)
    return {"ends_at": c.ends_at.isoformat()}


@app.post("/settle")
def settle(s: Db, actor: Actor) -> dict:
    return {"settled": ledger.settle_open_bets(s, actor)}


# --- operations ----------------------------------------------------------------------------------


@app.get("/audit")
def audit_log(s: Db, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict:
    intact, broken_at = audit.verify(s)
    rows = s.scalars(select(AuditLog).order_by(AuditLog.seq.desc()).limit(limit))
    return {
        "intact": intact,
        "broken_at": broken_at,
        "records": [
            {
                "seq": r.seq,
                "at": r.at.isoformat(),
                "actor": r.actor,
                "action": r.action,
                "payload": r.payload,
                "hash": r.hash,
            }
            for r in rows
        ],
    }


@app.get("/quality")
def quality(s: Db, include_resolved: bool = False) -> list[dict]:
    """One line per check and source, worst first."""
    i = DataQualityIssue
    q = select(i.check_name, i.severity, i.provider, func.sum(i.affected), func.max(i.detail), func.max(i.detected_at))
    if not include_resolved:
        q = q.where(i.resolved_at.is_(None))
    order = {"critical": 0, "warning": 1, "info": 2}
    rows = s.execute(q.group_by(i.check_name, i.severity, i.provider)).all()
    return [
        {
            "check": check,
            "severity": severity,
            "provider": provider,
            "affected": int(affected or 0),
            "detail": detail,
            "detected_at": at.isoformat(),
        }
        for check, severity, provider, affected, detail, at in sorted(rows, key=lambda r: (order.get(r[1], 3), -r[3]))
    ]


@app.get("/coverage")
def data_coverage(s: Db) -> dict:
    """Totals, and how full each field is by source."""
    return cache.cached("coverage", 6 * 3600, lambda: {"summary": coverage.summary(s), "fields": coverage.fields(s)})


@app.get("/sources")
def sources(s: Db) -> list[dict]:
    return cache.cached("sources", 300, lambda: queries.source_status(s))


@app.get("/providers")
def providers() -> list[dict]:
    return describe_all()


@app.get("/jobs")
def jobs(s: Db) -> list[dict]:
    return [
        {
            "job": j.job,
            "status": j.status,
            "started_at": j.started_at.isoformat(),
            "finished_at": j.finished_at.isoformat() if j.finished_at else None,
            "detail": j.detail,
        }
        for j in s.scalars(select(JobRun).order_by(JobRun.id.desc()).limit(50))
    ]
