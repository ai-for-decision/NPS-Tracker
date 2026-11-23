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


@run_app.command("daily")
def run_daily() -> None:
    """NAV + prices + portfolio polling + compute."""
    _not_yet("`nps run daily`", "M1")


@run_app.command("backfill")
def run_backfill(from_: str = typer.Option(..., "--from", help="YYYY-MM")) -> None:
    """Fetch history from a month onwards."""
    _not_yet("`nps run backfill`", "M1")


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
