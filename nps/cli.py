"""The `nps` command. The operator only ever runs these commands."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(no_args_is_help=True, add_completion=False, help="NPS Portfolio Tracker")
run_app = typer.Typer(no_args_is_help=True, help="Fetch data and recompute.")
schedule_app = typer.Typer(no_args_is_help=True, help="Manage the OS scheduled job.")
app.add_typer(run_app, name="run")
app.add_typer(schedule_app, name="schedule")
console = Console()


def _not_yet(what: str, milestone: str) -> None:
    console.print(f"[yellow]{what} is not built yet. It arrives in milestone {milestone}.[/yellow]")
    raise typer.Exit(2)


@app.command()
def doctor(offline: bool = typer.Option(False, help="Skip the internet checks.")) -> None:
    """Check tools, database, folders and that every source website is reachable."""
    from nps import doctor as d

    with console.status("Running checks (sources are fetched slowly on purpose)..."):
        checks, path = d.run(offline=offline)
    style = {d.OK: "green", d.WARN: "yellow", d.FAIL: "red"}
    table = Table(show_lines=False)
    for col in ("", "Group", "Check", "Result"):
        table.add_column(col, overflow="fold")
    for c in checks:
        table.add_row(d.ICON[c.status], c.group, c.name, f"[{style[c.status]}]{c.detail}[/]")
    console.print(table)
    fails = [c for c in checks if c.status == d.FAIL]
    warns = [c for c in checks if c.status == d.WARN]
    console.print(f"\n{len(checks) - len(fails) - len(warns)} ok, {len(warns)} warnings, {len(fails)} failed")
    console.print(f"Report: {path}")
    raise typer.Exit(1 if fails else 0)


def _run_job(job: str, fn) -> None:
    """Run a job with a run_log row, a runs.log line and a clear summary. Exit 1 on failure."""
    import json
    from datetime import datetime, timezone

    from nps.db import get_db
    from nps.doctor import log_run

    db = get_db()
    with db.engine.begin() as conn:
        run_id = conn.execute(db.t.run_log.insert().values(job=job, status="running")).inserted_primary_key[0]
    status, detail = "failed", {}
    try:
        detail = fn(db) or {}
        status = "partial" if detail.get("errors") or detail.get("quarantined") else "ok"
    except Exception as e:
        detail = {"error": f"{type(e).__name__}: {e}"}
        raise
    finally:
        with db.engine.begin() as conn:
            conn.execute(db.t.run_log.update().where(db.t.run_log.c.id == run_id).values(
                status=status, finished_at=datetime.now(timezone.utc), detail=json.dumps(detail, default=str)))
        log_run(f"{job} {status} " + json.dumps(detail, default=str)[:500])
        console.print(f"[bold]{job}: {status}[/bold]")
        for k, v in detail.items():
            console.print(f"  {k}: {v if not isinstance(v, list) or len(v) < 8 else f'{len(v)} items, first: {v[:5]}'}")
    if status != "ok":
        raise typer.Exit(1)


def _nav_detail(s) -> dict:
    return {"files": s.files, "rows_inserted": s.inserted, "nav_conflicts": s.conflicts,
            "latest_nav_date": s.latest_date, "quarantined": s.quarantined, "errors": s.errors}


def _compute(db) -> dict:
    from nps.compute import returns

    n = returns.recompute(db)
    return {"return_rows": n}


@run_app.command("daily")
def run_daily() -> None:
    """NAV (+ later: prices, portfolio polling) and recompute. Safe to run repeatedly."""
    from nps.http import PoliteClient
    from nps.jobs import nav

    def job(db):
        with PoliteClient() as client:
            d = _nav_detail(nav.run_daily(db, client))
        d.update(_compute(db))
        return d

    _run_job("daily", job)


@run_app.command("backfill")
def run_backfill(
    from_: str = typer.Option(None, "--from", help="YYYY-MM. Omit for full history."),
    code: list[str] = typer.Option(None, "--code", help="Only these scheme codes (repeatable)."),
) -> None:
    """Fetch NAV history (full history by default) and recompute."""
    from datetime import date

    from nps.http import PoliteClient
    from nps.jobs import nav

    since = date.fromisoformat(from_ + "-01") if from_ else None

    def job(db):
        with PoliteClient() as client, console.status("starting...") as st:
            s = nav.run_backfill(db, client, since=since, codes=code or None,
                                 progress=lambda i, n, c: st.update(f"NAV history {i}/{n}: {c}"))
        d = _nav_detail(s)
        d.update(_compute(db))
        return d

    _run_job("backfill", job)


@app.command()
def verify(month: str = typer.Option(..., help="YYYY-MM")) -> None:
    """Build reports/verify_<month>.html."""
    _not_yet("`nps verify`", "M3")


@app.command()
def serve() -> None:
    """Start the API and web app and open the browser."""
    _not_yet("`nps serve`", "M1")


@app.command()
def status() -> None:
    """Last runs, what's missing this month, quarantine count."""
    _not_yet("`nps status`", "M1")


@schedule_app.command("install")
def schedule_install() -> None:
    _not_yet("`nps schedule install`", "M4")


@schedule_app.command("status")
def schedule_status() -> None:
    _not_yet("`nps schedule status`", "M4")


@schedule_app.command("remove")
def schedule_remove() -> None:
    _not_yet("`nps schedule remove`", "M4")


if __name__ == "__main__":
    app()
