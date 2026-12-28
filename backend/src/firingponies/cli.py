"""Command line: ``fp --help``."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from .notice import NOTICE

app = typer.Typer(
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help=f"Horse-racing research platform. Paper betting only.\n\n{NOTICE}",
)


@app.command()
def seed() -> None:
    """Load reference tracks and takeout rates."""
    from .db import session_scope
    from .ingest.seed import seed as run

    with session_scope() as s:
        run(s)
    typer.echo("Reference data loaded.")


@app.command("fetch-ohenery")
def fetch_ohenery(
    source: Annotated[Path | None, typer.Option(help="Use a local copy instead of downloading.")] = None,
) -> None:
    """Download the March 2019 research dataset at a pinned version and check its hash."""
    from .providers.ohenery import OheneryProvider, download

    typer.echo(OheneryProvider.licence.summary)
    typer.echo(f"Saved to {download(source)}")


@app.command("load-triple-crown")
def load_triple_crown(archive: Path) -> None:
    """Unpack the owner-supplied Triple Crown starter zip into the data folder."""
    from .providers.triple_crown import unpack

    typer.echo(f"Saved to {unpack(archive)}")


@app.command("load-pack")
def load_pack(archive: Path) -> None:
    """Unpack the owner-supplied regional results pack into the data folder."""
    from .providers.regional_index import unpack

    typer.echo(f"Saved to {unpack(archive)}")


@app.command("load-kra-copy")
def load_kra_copy(archive: Path) -> None:
    """Unpack the public copy of KRA open data (horseai.sqlite.zst) into the data folder."""
    import shutil

    import zstandard

    from .providers.kra_copy import ARCHIVE, path

    out = path()
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(archive, out.with_name(ARCHIVE))
    with archive.open("rb") as src, out.open("wb") as dst:
        zstandard.ZstdDecompressor().copy_stream(src, dst)
    if out.read_bytes()[:16] != b"SQLite format 3\x00":
        raise typer.BadParameter("this is not the expected database")
    typer.echo(f"Saved to {out}. Next: fp ingest kra_copy")


@app.command("sources")
def sources(out: Annotated[Path | None, typer.Option(help="Also write the register as a page")] = None) -> None:
    """Store the source and licensing register."""
    from .db import session_scope
    from .ingest.register import render, store

    with session_scope() as s:
        n = store(s)
        if out:
            out.write_text(render(s))
    typer.echo(f"{n} sources in the register.")


@app.command("ratings")
def ratings(provider: str | None = None, files: bool = True) -> None:
    """Rate every run held. Recent ratings go to the database, the full history to Parquet files."""
    from .clock import real_now
    from .config import get_settings
    from .db import session_scope
    from .ratings.store import groups, rate

    folder = get_settings().data_dir / "exports" / "ratings" if files else None
    with session_scope() as s:
        todo = [g for g in groups(s) if provider in (None, g[0])]
    for g in todo:
        with session_scope() as s:
            n = rate(s, *g, folder, at=real_now())
        typer.echo(f"{'/'.join(g)}: " + ", ".join(f"{v:,} {k.replace('_', ' ')}" for k, v in n.items()))


@app.command("export")
def export_all(folder: Path | None = None) -> None:
    """Write every table to CSV and Parquet, and all of them to one DuckDB file."""
    from .config import get_settings
    from .db import session_scope
    from .exports import export

    out = folder or get_settings().data_dir / "exports"
    with session_scope() as s:
        for name, n in export(s, out).items():
            typer.echo(f"{name}: {n:,}")
    typer.echo(f"Written to {out}. Most sources do not allow these files to be passed on.")


@app.command("coverage")
def coverage(out: Annotated[Path | None, typer.Option(help="Write the report here")] = None) -> None:
    """Report what is held: races, runners, places, dates and how full each field is."""
    from .db import session_scope
    from .ingest.coverage import render

    with session_scope() as s:
        page = render(s)
    if out:
        out.write_text(page)
    typer.echo(page if not out else f"Written to {out}")


@app.command("dictionary")
def dictionary(out: Path) -> None:
    """Write the data dictionary."""
    from .dictionary import render

    out.write_text(render())
    typer.echo(f"Written to {out}")


@app.command("load-france")
def load_france(archive: Path) -> None:
    """Index the French racing archive (raw.tar.gz) in the data folder. The archive itself is not needed after."""
    from .providers.pmu_history import unpack

    typer.echo(f"{unpack(archive):,} records indexed. Next: fp ingest pmu_history --since 2022-01-01")


@app.command("load-world")
def load_world(parquet: Path) -> None:
    """Copy the world results file (raceform.parquet) into the data folder."""
    import shutil

    from .providers.world_results import folder

    folder().mkdir(parents=True, exist_ok=True)
    shutil.copyfile(parquet, folder() / "raceform.parquet")
    typer.echo("Saved. Next: fp ingest world_results --since 2021-01-01")


Meets = Annotated[str, typer.Option(help="1 Seoul, 2 Jeju, 3 Busan-Gyeongnam, 4 Yeongcheon")]


@app.command("kra-check")
def kra_check() -> None:
    """Test the KRA key: one small request to every service, reporting what each one said."""
    from datetime import timedelta

    from .clock import real_now
    from .providers.http import QuotaExhausted, SourceError
    from .providers.kra import OPERATIONS, KraClient, MissingKey

    try:
        client = KraClient()
    except MissingKey as exc:
        typer.echo(str(exc))
        raise typer.Exit(2) from None
    day = real_now().date()
    while day.weekday() != 6:  # Seoul races on Sundays
        day -= timedelta(days=1)
    d, failed = f"{day:%Y%m%d}", 0
    ask = {"ai": {"rccrs_cd": 1, "race_dt": d}, "seoul": {"rc_date_fr": d, "rc_date_to": d}, "horses": {"meet": 4}}
    for name, op in OPERATIONS.items():
        try:
            said = f"works, {len(client.fetch(name, **ask.get(name, {'meet': 1, 'rc_date': d})))} rows"
        except (SourceError, QuotaExhausted) as exc:
            said, failed = f"FAILED: {exc}", failed + 1
        typer.echo(f"{op.dataset}  {op.title:<48} {said}")
    raise typer.Exit(1 if failed else 0)


@app.command("kra-backfill")
def kra_backfill(
    start: Annotated[str, typer.Option(help="First month, YYYY-MM")] = "2024-01",
    end: Annotated[str | None, typer.Option(help="Last month, YYYY-MM. Default: this month")] = None,
    meets: Meets = "1,2,3,4",
    extras: Annotated[bool, typer.Option(help="Also fetch turnover, start times and all dividends")] = True,
    max_requests: Annotated[int, typer.Option(help="Stop after this many calls and resume next time")] = 2500,
) -> None:
    """Download Korean history month by month. Safe to stop and rerun: finished months are skipped."""
    from datetime import date

    from .db import session_scope
    from .ingest.quality import run_checks
    from .ingest.service import counts
    from .providers.http import PoliteClient
    from .providers.kra import KraClient, MissingKey
    from .workers.kra import backfill

    try:
        client = KraClient(http=PoliteClient(min_interval=0.4, max_requests=max_requests))
    except MissingKey as exc:
        typer.echo(str(exc))
        raise typer.Exit(2) from None
    last = date.fromisoformat(f"{end}-01") if end else None
    done = backfill(client, date.fromisoformat(f"{start}-01"), last, [int(x) for x in meets.split(",")], extras)
    typer.echo(str(done))
    with session_scope() as s:
        issues, stored = run_checks(s), counts(s)
    typer.echo(f"Stored: {stored}. Open data-quality issues: {issues}")
    raise typer.Exit(1 if done.failed else 0)


@app.command("kra-horses")
def kra_horses() -> None:
    """Fetch parents and birth years for Korean horses."""
    from .db import session_scope
    from .providers.kra import KraClient
    from .workers.kra import load_profiles

    with session_scope() as s:
        n = load_profiles(s, KraClient())
    typer.echo(f"{n} horse profiles stored.")


@app.command("kra-cross-check")
def kra_cross_check(day: str, meet: int = 1) -> None:
    """Compare one stored race day with KRA's other result services. Day is YYYY-MM-DD."""
    from datetime import date

    from .db import session_scope
    from .providers.kra import KraClient
    from .workers.kra import cross_check

    with session_scope() as s:
        for line in cross_check(s, KraClient(), meet, date.fromisoformat(day)):
            typer.echo(line)


@app.command("price-check")
def price_check(provider: str, out: Path) -> None:
    """Compare official payouts with final odds and work out the implied takeout."""
    from .db import session_scope
    from .market.price_check import check, render
    from .providers.registry import ADAPTERS

    cls = ADAPTERS[provider]
    with session_scope() as s:
        rows = check(s, provider)
    if not rows:
        raise typer.BadParameter(f"no official races with final odds are stored for {provider}")
    out.write_text(render(rows, cls.name, cls.licence.summary, NOTICE))
    typer.echo(f"Wrote {out}")


@app.command()
def ingest(
    provider: str,
    since: Annotated[str | None, typer.Option(help="First day, YYYY-MM-DD")] = None,
    until: Annotated[str | None, typer.Option(help="Day to stop before, YYYY-MM-DD")] = None,
    abroad: Annotated[bool, typer.Option(help="world_results only: leave out Britain and Ireland")] = False,
) -> None:
    """Load every race a provider has, or those in a period, then run data-quality checks."""
    from datetime import UTC, datetime

    from .clock import real_now
    from .db import session_scope
    from .ingest.quality import run_checks
    from .ingest.service import counts, ingest_races
    from .providers.base import RaceProvider
    from .providers.registry import get_provider
    from .providers.world_results import WorldResultsProvider

    p = get_provider(provider)  # refuses a source that is switched off or not acknowledged
    if not isinstance(p, RaceProvider):
        raise typer.BadParameter(f"{provider} does not supply races")
    if abroad and provider != "world_results":
        raise typer.BadParameter("--abroad applies to world_results only")

    def source():
        return WorldResultsProvider(abroad_only=True) if abroad else get_provider(provider)

    if since is None:
        with session_scope() as s:
            n = ingest_races(s, source())
    else:
        # Three months at a time, each saved on its own, so an interruption loses little.
        n, lo = 0, datetime.fromisoformat(since).replace(tzinfo=UTC)
        end = datetime.fromisoformat(until).replace(tzinfo=UTC) if until else real_now()
        while lo < end:
            y, m = divmod(lo.year * 12 + lo.month + 2, 12)
            hi = min(datetime(y, m + 1, 1, tzinfo=UTC), end)
            with session_scope() as s:
                n += ingest_races(s, source(), lo, hi)
            typer.echo(f"{lo:%Y-%m-%d} to {hi:%Y-%m-%d}: {n:,} races so far")
            lo = hi
    with session_scope() as s:
        issues, stored = run_checks(s), counts(s)
    # Print after the commit, so a closed pipe cannot roll the load back.
    typer.echo(f"{n} races read. Stored: {stored}")
    typer.echo(f"Open data-quality issues: {issues}")


@app.command()
def validate(
    breed: str = "thoroughbred",
    provider: str | None = None,
    takeout: float | None = None,
    discipline: Annotated[str | None, typer.Option(help="For example jumps")] = None,
    country: Annotated[str | None, typer.Option(help="Three-letter codes, comma separated")] = None,
) -> None:
    """Run the walk-forward protocol and save the model run, predictions and backtest."""
    _validate(breed, provider, takeout, False, discipline, country)


@app.command("final-test")
def final_test(
    breed: str,
    provider: str,
    sure: Annotated[bool, typer.Option("--yes", help="Use up a look at the final test")] = False,
    discipline: str | None = None,
    country: str | None = None,
) -> None:
    """Score the locked final test period. Do this once, after every choice is made: each look is counted."""
    if not sure:
        raise typer.BadParameter("pass --yes to confirm")
    _validate(breed, provider, None, True, discipline, country)


def _validate(breed, provider, takeout, final, discipline, country) -> None:
    from .backtest.pipeline import validate as run
    from .db import session_scope

    with session_scope() as s:
        countries = country.split(",") if country else None
        model, bt = run(s, breed, provider, takeout, final=final, discipline=discipline, countries=countries)
        lines = [f"Model run {model.id}, backtest {bt.id}: {bt.name}", *(f"  warning: {w}" for w in bt.warnings)]
    typer.echo("\n".join([*lines, NOTICE]))


@app.command()
def forecast(
    breed: str = "thoroughbred",
    provider: str = "kra",
    discipline: str | None = None,
    country: Annotated[str | None, typer.Option(help="Three-letter codes, comma separated")] = None,
    days: int = 7,
) -> None:
    """Forecast races still to be run, with models refitted on every result so far. Needs a validate run first."""
    from .db import session_scope
    from .ml.forecast import NotValidated
    from .ml.forecast import forecast as make

    try:
        with session_scope() as s:
            run = make(s, provider, breed, discipline, country.split(",") if country else None, days)
            said = f"{run.config['races']} races forecast (model run {run.id})." if run else "No race to forecast."
    except NotValidated as exc:
        raise typer.BadParameter(str(exc)) from None
    typer.echo(f"{said}\n{NOTICE}")


@app.command()
def report(backtest_id: int, out: Path) -> None:
    """Write a saved backtest as Markdown."""
    from .backtest.report import render
    from .db import session_scope
    from .orm import Backtest

    with session_scope() as s:
        b = s.get(Backtest, backtest_id)
        if b is None:
            raise typer.BadParameter(f"no backtest {backtest_id}")
        out.write_text(render(b))
    typer.echo(f"Wrote {out}")


@app.command()
def reports(folder: Path) -> None:
    """Write the latest run of every test to a folder, with an overview."""
    from sqlalchemy import select

    from .backtest.report import overview, page, render
    from .db import session_scope
    from .orm import Backtest

    with session_scope() as s:
        latest = {page(b)[0]: b for b in s.scalars(select(Backtest).order_by(Backtest.id))}
        for name, b in latest.items():
            (folder / name).write_text(render(b))
        (folder / "README.md").write_text(overview(list(latest.values())))
    typer.echo(f"Wrote {len(latest)} reports and an overview")


@app.command()
def job(name: str) -> None:
    """Run one scheduled job now."""
    from .workers.jobs import JOBS, run_job

    if name not in JOBS:
        raise typer.BadParameter(f"choose from: {', '.join(JOBS)}")
    typer.echo(run_job(name))


@app.command()
def worker() -> None:
    """Run the scheduler until stopped."""
    from .workers.jobs import start

    start()


@app.command("verify-audit")
def verify_audit() -> None:
    """Check the audit log's hash chain."""
    from .db import session_scope
    from .risk.audit import verify

    with session_scope() as s:
        ok, broken = verify(s)
    typer.echo("Audit log is intact." if ok else f"Audit log is broken at record {broken}.")
    raise typer.Exit(0 if ok else 1)


if __name__ == "__main__":
    app()
