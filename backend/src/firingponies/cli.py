"""Command line: ``fp --help``."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from .notice import NOTICE

app = typer.Typer(no_args_is_help=True, help=f"Horse-racing research platform. Paper betting only.\n\n{NOTICE}")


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
def ingest(provider: str) -> None:
    """Load every race a provider has, then run data-quality checks."""
    from .db import session_scope
    from .ingest.quality import run_checks
    from .ingest.service import counts, ingest_races
    from .providers.base import RaceProvider
    from .providers.registry import get_provider

    p = get_provider(provider)
    if not isinstance(p, RaceProvider):
        raise typer.BadParameter(f"{provider} does not supply races")
    with session_scope() as s:
        n, issues, stored = ingest_races(s, p), run_checks(s), counts(s)
    # Print after the commit, so a closed pipe cannot roll the load back.
    typer.echo(f"{n} races read. Stored: {stored}")
    typer.echo(f"Open data-quality issues: {issues}")


@app.command()
def validate(breed: str = "thoroughbred", provider: str | None = None, takeout: float = 0.17) -> None:
    """Run the walk-forward protocol and save the model run, predictions and backtest."""
    from .backtest.pipeline import validate as run
    from .db import session_scope

    with session_scope() as s:
        model, bt = run(s, breed, provider, takeout)
        lines = [f"Model run {model.id}, backtest {bt.id}: {bt.name}", *(f"  warning: {w}" for w in bt.warnings)]
    typer.echo("\n".join([*lines, NOTICE]))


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
