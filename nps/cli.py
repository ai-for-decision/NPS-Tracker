"""The `nps` command. The operator only ever runs these commands."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(no_args_is_help=True, add_completion=False, help="NPS Portfolio Tracker")
run_app = typer.Typer(no_args_is_help=True, help="Fetch data and recompute.")
schedule_app = typer.Typer(no_args_is_help=True, help="Manage the OS scheduled job.")
inbox_app = typer.Typer(no_args_is_help=True, help="Folder watcher for files saved by hand (~/NPS Inbox).")
content_app = typer.Typer(no_args_is_help=True, help="Video content: chapters, titles, descriptions, social posts.")
data_app = typer.Typer(no_args_is_help=True, help="Share the database through GitHub (the repo's `data` branch).")
app.add_typer(run_app, name="run")
app.add_typer(schedule_app, name="schedule")
app.add_typer(inbox_app, name="inbox")
app.add_typer(content_app, name="content")
app.add_typer(data_app, name="data")
site_app = typer.Typer(no_args_is_help=True, help="The hosted website (GitHub Pages + Firebase): its data files.")
app.add_typer(site_app, name="site")
annotate_app = typer.Typer(no_args_is_help=True, help="Live annotator sessions -> branded post cards and post drafts.")
app.add_typer(annotate_app, name="annotate")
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

    from nps.compute import holding_change

    from nps.jobs import sectors

    n = returns.recompute(db)
    out = {"return_rows": n, "holding_change_rows": holding_change.recompute(db)}
    try:  # sector reference data from MF disclosures already in the raw store (reads each file once)
        out.update(sectors.refresh(db))
    except Exception as e:  # never block the daily run; reported like any other error
        out["sector_error"] = f"{type(e).__name__}: {e}"
    return out


PORTFOLIO_PFS = ["lic", "aditya_birla", "icici", "dsp", "axis"]  # reachable PFs (SBI/UTI/Kotak/HDFC blocked, Tata down)


def _portfolios(db, client, months: int = 2) -> dict:
    from nps.jobs import holdings

    out = {"portfolios_loaded": [], "quarantined": [], "errors": []}
    for pf in PORTFOLIO_PFS:
        try:
            s = holdings.fetch_recent(db, client, pf, months=months)
            out["portfolios_loaded"] += s.loaded
            out["quarantined"] += s.quarantined
        except Exception as e:  # one PF failing must not stop the others
            out["errors"].append(f"{pf}: {type(e).__name__}: {e}")
    return out


def _poll_portfolios_today(db) -> bool:
    """Days 1-20 of the month: every run. Otherwise: if no portfolio poll in the last 7 days."""
    from datetime import date, datetime, timedelta, timezone

    import sqlalchemy as sa

    if date.today().day <= 20:
        return True
    with db.engine.connect() as c:
        last = c.execute(sa.select(sa.func.max(db.t.fetch_log.c.fetched_at)).where(db.t.fetch_log.c.source.like("pf_%"))).scalar()
    if last is None:
        return True
    last = datetime.fromisoformat(str(last)) if isinstance(last, str) else last
    last = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
    return last < datetime.now(timezone.utc) - timedelta(days=7)


@run_app.command("daily")
def run_daily(
    publish: bool = typer.Option(False, "--publish", help="Afterwards, publish the database for the website (the `data` branch)."),
) -> None:
    """NAV (+ later: prices, portfolio polling) and recompute. Safe to run repeatedly."""
    from nps.http import PoliteClient
    from nps.jobs import nav

    from nps.jobs import inception

    def job(db):
        with PoliteClient() as client:
            d = _nav_detail(nav.run_daily(db, client))
            if inception.stale(db):
                from nps.sources import npst_msf

                inc = inception.refresh(db, client)
                d["errors"] = d["errors"] + inc.pop("errors")
                d.update(inc)
                d.update(npst_msf.refresh(db, client))  # weekly, with the inception dates
            if _poll_portfolios_today(db):
                from nps.jobs import mf as mfjob

                pr = _portfolios(db, client)
                d["errors"] += pr.pop("errors")
                d["quarantined"] = d["quarantined"] + pr.pop("quarantined")
                d.update(pr)
                try:
                    mr = mfjob.run(db, client, months=2)
                    d["errors"] += mr.pop("errors")
                    d["quarantined"] += mr.pop("quarantined")
                    d.update({f"mf_{k}" if not k.startswith("mf") else k: v for k, v in mr.items()})
                except Exception as e:
                    d["errors"].append(f"mf demo: {type(e).__name__}: {e}")
            from nps.jobs import inbox as inboxjob

            ib = inboxjob.ingest(db)
            d["inbox_loaded"] = ib.loaded
            d["errors"] += ib.attention
        d.update(_compute(db))
        return d

    _run_job("daily", job)
    if publish:  # the website rebuilds from the `data` branch every night at 23:30 (.github/workflows/site.yml)
        from nps import datashare

        r = datashare.publish("origin", True)
        console.print(f"Published for the website: data as of {r['data_as_of']}" if r["pushed"] else "Not published (push failed).")


@run_app.command("backfill")
def run_backfill(
    from_: str = typer.Option(None, "--from", help="YYYY-MM. Omit for full history."),
    code: list[str] = typer.Option(None, "--code", help="Only these scheme codes (repeatable)."),
) -> None:
    """Fetch NAV history (full history by default) and recompute."""
    from datetime import date

    from nps.http import PoliteClient
    from nps.jobs import inception, nav

    since = date.fromisoformat(from_ + "-01") if from_ else None

    def job(db):
        with PoliteClient() as client, console.status("starting...") as st:
            s = nav.run_backfill(db, client, since=since, codes=code or None,
                                 progress=lambda i, n, c: st.update(f"NAV history {i}/{n}: {c}"))
            st.update("NPS Trust inception dates...")
            inc = inception.refresh(db, client)
        d = _nav_detail(s)
        d["errors"] = d["errors"] + inc.pop("errors")
        d.update(inc)
        d.update(_compute(db))
        return d

    _run_job("backfill", job)


@run_app.command("portfolios")
def run_portfolios(months: int = typer.Option(7, help="How many recent months to fetch per PF.")) -> None:
    """Fetch, gate and load recent monthly portfolios (LIC, Aditya Birla) and recompute changes."""
    from nps.http import PoliteClient

    def job(db):
        with PoliteClient() as client:
            d = _portfolios(db, client, months=months)
        d.update(_compute(db))
        return d

    _run_job("portfolios", job)


@app.command()
def ingest(quiet: bool = typer.Option(False, "--quiet", help="No console table (used by the folder watcher).")) -> None:
    """Load portfolio files saved into the inbox folder, then recompute. Safe to run any time."""
    from nps import config
    from nps.jobs import inbox

    result = {}

    def job(db):
        r = inbox.ingest(db)
        d = {"inbox": str(config.INBOX_DIR), "loaded": r.loaded, "already_loaded": r.already, "errors": r.attention}
        if r.loaded:
            d.update(_compute(db))
        result.update(d)
        return d

    try:
        _run_job("ingest", job) if not quiet else _run_job_quiet("ingest", job)
    finally:
        if result.get("loaded") or result.get("errors"):
            parts = [f"Loaded: {', '.join(result['loaded'])}"] if result.get("loaded") else []
            if result.get("errors"):
                parts.append(f"Needs attention: {len(result['errors'])} file(s) - see 'needs-attention' in the inbox")
            inbox.notify("NPS Tracker", " · ".join(parts))


def _run_job_quiet(job_name: str, fn) -> None:
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        try:
            _run_job(job_name, fn)
        except typer.Exit:
            pass


LAUNCH_LABEL = "in.nps-tracker.inbox"


def _plist_path():
    from pathlib import Path

    return Path.home() / "Library" / "LaunchAgents" / f"{LAUNCH_LABEL}.plist"


@inbox_app.command("install")
def inbox_install() -> None:
    """Watch the inbox folder: any file saved there is loaded within seconds (macOS LaunchAgent)."""
    import os
    import plistlib
    import shutil
    import subprocess
    from pathlib import Path

    from nps import config

    config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
    nps_bin = shutil.which("nps") or str(Path.home() / ".local/bin/nps")
    plist = {
        "Label": LAUNCH_LABEL,
        "ProgramArguments": [nps_bin, "ingest", "--quiet"],
        "WatchPaths": [str(config.INBOX_DIR)],
        "RunAtLoad": True,
        "StandardOutPath": str(config.REPORTS_DIR / "inbox-watcher.log"),
        "StandardErrorPath": str(config.REPORTS_DIR / "inbox-watcher.log"),
        "EnvironmentVariables": {"PATH": f"{Path.home() / '.local/bin'}:/usr/bin:/bin:/usr/sbin:/sbin"},
    }
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = _plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LAUNCH_LABEL}"], capture_output=True)
    path.write_bytes(plistlib.dumps(plist))
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        console.print(f"[red]Could not start the watcher:[/red] {r.stderr.strip()}")
        raise typer.Exit(1)
    console.print(f"Watching [bold]{config.INBOX_DIR}[/bold]. Save portfolio files there; they load automatically.")


@inbox_app.command("status")
def inbox_status() -> None:
    import os
    import subprocess

    from nps import config

    r = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{LAUNCH_LABEL}"], capture_output=True, text=True)
    console.print(f"Inbox: {config.INBOX_DIR}")
    console.print("Watcher: [green]running[/green]" if r.returncode == 0 else "Watcher: [red]not installed[/red] (run: nps inbox install)")
    for sub in ("processed", "needs-attention"):
        d = config.INBOX_DIR / sub
        n = len([f for f in d.iterdir() if not f.name.endswith(".txt")]) if d.exists() else 0
        console.print(f"  {sub}: {n} file(s)")


@inbox_app.command("remove")
def inbox_remove() -> None:
    import os
    import subprocess

    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LAUNCH_LABEL}"], capture_output=True)
    _plist_path().unlink(missing_ok=True)
    console.print("Watcher removed. Files already in the inbox are left as they are.")


@run_app.command("mf")
def run_mf(months: int = typer.Option(6, help="Months of portfolios per fund."),
           amc: list[str] = typer.Option(None, help="Only these adapters, e.g. --amc mf_dsp (repeatable).")) -> None:
    """Mutual funds in sources/mf_universe.yaml: NAVs (checked against AMFI) and monthly portfolios."""
    from nps.http import PoliteClient
    from nps.jobs import mf as mfjob

    def job(db):
        with PoliteClient(timeout=60) as client:
            d = mfjob.run(db, client, months=months, only=set(amc) if amc else None)
        d.update(_compute(db))
        return d

    _run_job("mf", job)


@app.command()
def verify(
    month: str = typer.Option(None, help="YYYY-MM holdings month (M3). Omit to check NAV returns against NPS Trust."),
) -> None:
    """Build a verification report for the operator."""
    if month:
        from datetime import date as _date

        from nps.reports import verify_month

        def mjob(db):
            path = verify_month.build(db, _date.fromisoformat(month + "-01"))
            console.print(f"Report: {path}")
            return {"report": str(path)}

        _run_job("verify_month", mjob)
        return

    from nps.http import PoliteClient
    from nps.reports import returns_check

    def job(db):
        with PoliteClient() as client, console.status("starting...") as st:
            path, counts = returns_check.build(db, client, progress=lambda i, n, s: st.update(f"NPS Trust returns {i}/{n}: {s}"))
        console.print(f"Report: {path}")
        return {**counts, "report": str(path),
                **({"errors": [f"{counts['mismatch']} mismatches"]} if counts["mismatch"] else {})}

    _run_job("verify_returns", job)


def _web_needs_build() -> bool:
    from nps import config

    web, out = config.ROOT / "web", config.ROOT / "web" / "out" / "index.html"
    if not out.exists():
        return True
    if __import__("os").environ.get("NPS_WEB_PREBUILT"):  # Docker: the web app was built in the image, no Node at run time
        return False
    built = out.stat().st_mtime
    srcs = [p for d in ("app", "components", "lib") for p in (web / d).rglob("*") if p.is_file()]
    srcs += [web / "package.json", web / "next.config.ts"]
    return any(p.stat().st_mtime > built for p in srcs if p.exists())


@app.command()
def serve(
    port: int = typer.Option(8000, help="Port for the local server."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Don't open the browser."),
    host: str = typer.Option("127.0.0.1", help="Address to listen on (0.0.0.0 inside Docker)."),
) -> None:
    """Start the local app (API + web on one port) and open the browser."""
    import shutil
    import subprocess
    import threading
    import webbrowser
    from pathlib import Path

    import uvicorn

    from nps import config

    if _web_needs_build():
        npm = shutil.which("npm") or str(Path.home() / ".local/bin/npm")
        env = {**__import__("os").environ, "PATH": f"{Path.home() / '.local/bin'}:{__import__('os').environ.get('PATH', '')}"}
        console.print("Building the web app (first run or code changed)...")
        if not (config.ROOT / "web" / "node_modules").exists():
            subprocess.run([npm, "install", "--silent"], cwd=config.ROOT / "web", check=True, env=env)
        subprocess.run([npm, "run", "build"], cwd=config.ROOT / "web", check=True, env=env,
                       stdout=subprocess.DEVNULL)
    from nps.api.app import create_app
    from nps.db import get_db

    get_db()  # migrate once, before any request
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '127.0.0.1') else host}:{port}/"
    console.print(f"NPS Tracker running at [bold]{url}[/bold]  (Ctrl+C to stop)")
    if not no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")


@app.command()
def sources() -> None:
    """Write SOURCES.md: every website the tracker reads, from the code."""
    from nps.reports import sources_list

    console.print(f"Wrote {sources_list.write()}")


@app.command()
def checkpoint(
    to: str = typer.Option(str(__import__("pathlib").Path.home() / "NPS Checkpoints"), help="Folder to write the checkpoint into."),
    with_raw: bool = typer.Option(False, "--with-raw", help="Also include every downloaded source file (larger)."),
) -> None:
    """One file with everything needed to run elsewhere: all code (full git history) + a database snapshot."""
    import sqlite3
    import subprocess
    import tarfile
    import tempfile
    from datetime import datetime
    from pathlib import Path

    from nps import config

    out_dir = Path(to).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    archive = out_dir / f"nps-checkpoint-{stamp}.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        subprocess.run(["git", "bundle", "create", str(tmp / "nps-code.bundle"), "--all"], cwd=config.ROOT, check=True,
                       capture_output=True)
        src = sqlite3.connect(config.ROOT / "data" / "nps.db")
        dst = sqlite3.connect(tmp / "nps.db")
        src.backup(dst)  # consistent copy even while the app is running
        dst.close()
        src.close()
        (tmp / "RESTORE.txt").write_text(
            "1. git clone nps-code.bundle nps-tracker\n"
            "2. mkdir -p nps-tracker/data && cp nps.db nps-tracker/data/\n"
            + ("3. tar -xzf raw.tar.gz -C nps-tracker/data/   (the downloaded source files)\n" if with_raw else "")
            + "Then follow README.md in nps-tracker (Docker: docker compose up; or ./scripts/setup.sh).\n")
        with tarfile.open(archive, "w:gz") as tar:
            for name in ("nps-code.bundle", "nps.db", "RESTORE.txt"):
                tar.add(tmp / name, arcname=f"nps-checkpoint-{stamp}/{name}")
            if with_raw:
                tar.add(config.RAW_DIR, arcname=f"nps-checkpoint-{stamp}/raw")
    size = archive.stat().st_size / 1e6
    console.print(f"Checkpoint written: [bold]{archive}[/bold] ({size:.0f} MB)")
    console.print("It holds all code (full history) and a database snapshot. Copy it anywhere; RESTORE.txt inside says how.")


@app.command()
def status() -> None:
    """Last runs, data freshness, quarantine and conflict counts."""
    import sqlalchemy as sa

    from nps.db import get_db

    db = get_db()
    t = db.t
    with db.engine.connect() as c:
        runs = c.execute(sa.select(t.run_log).order_by(t.run_log.c.id.desc()).limit(5)).all()
        latest = c.execute(sa.select(sa.func.max(t.nav_daily.c.nav_date))).scalar()
        n_nav = c.execute(sa.select(sa.func.count()).select_from(t.nav_daily)).scalar()
        n_var = c.execute(sa.select(sa.func.count()).select_from(t.variant)).scalar()
        stale = c.execute(
            sa.select(sa.func.count()).select_from(
                sa.select(t.nav_daily.c.code).group_by(t.nav_daily.c.code)
                .having(sa.func.max(t.nav_daily.c.nav_date) < latest).subquery())).scalar() if latest else 0
        q = c.execute(sa.select(t.quarantine).where(t.quarantine.c.resolved_at.is_(None))).all()
        conflicts = c.execute(sa.select(sa.func.count()).select_from(t.nav_conflict)).scalar()
    console.print(f"Latest NAV date: [bold]{latest}[/bold]  ·  {n_var} variants  ·  {n_nav:,} NAV rows")
    console.print(f"Variants without a NAV on the latest date: {stale}")
    console.print(f"Open quarantine: {len(q)}  ·  NAV conflicts: {conflicts}")
    for r in q[:10]:
        console.print(f"  [red]quarantined[/red] {r.source}: {r.reason}")
    table = Table(title="Last runs")
    for col in ("job", "started", "status", "detail"):
        table.add_column(col, overflow="fold")
    for r in runs:
        table.add_row(r.job, str(r.started_at)[:19], r.status, (r.detail or "")[:160])
    console.print(table)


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


@content_app.command("make")
def content_make(
    transcript_file: str = typer.Argument(..., help="Transcript: YouTube transcript text, .srt, .vtt or Whisper .json."),
    month: str = typer.Option(..., help="Data month the video reviews, e.g. 2026-10."),
    category: str = typer.Option("Multi", help="Fund category code (Multi, Small, Mid, Flexi, LM, Focused, Innovation)."),
    schemes: str = typer.Option("", help="Instead of a category: comma-separated scheme keys."),
    title: str = typer.Option("", help="Working title (names the output folder)."),
    video_url: str = typer.Option("", help="YouTube link, used in social posts."),
    no_ai: bool = typer.Option(False, "--no-ai", help="Skip Claude; only write the prompt file and the code-built files."),
) -> None:
    """Turn one video's transcript into chapters, titles, a description and social posts (reports/content/...)."""
    from datetime import date
    from pathlib import Path

    from nps.content import pipeline
    from nps.content.generate import GenerationError

    y, m = (int(x) for x in month.split("-"))
    try:
        with console.status("Reading transcript, matching names, building the fact sheet..."):
            res = pipeline.make(Path(transcript_file), date(y, m, 1), None if schemes else category,
                                [k for k in schemes.split(",") if k] or None, title, video_url, use_ai=not no_ai)
    except GenerationError as e:
        console.print(f"[red]{e}[/red]  The prompt file was still written; you can paste it into Claude instead.")
        raise typer.Exit(1)
    for n in res.notes:
        console.print(f"- {n}")
    console.print(f"\nFolder: {res.folder}")
    if res.ai == "prompt":
        console.print("Next: paste prompt_for_claude.md into Claude, save the reply as response.json in that folder, then:\n"
                      f"  nps content render \"{res.folder}\"")
    else:
        console.print("Open START_HERE.md in that folder.")


@content_app.command("render")
def content_render(folder: str = typer.Argument(..., help="Output folder from `nps content make`, containing response.json.")) -> None:
    """Build the ready-to-post files from a Claude reply saved as response.json."""
    from pathlib import Path

    from nps.content import pipeline

    for n in pipeline.render(Path(folder)):
        console.print(f"- {n}")
    console.print(f"Open {Path(folder) / 'START_HERE.md'}")


@site_app.command("build")
def site_build(
    to: str = typer.Option("site-data", "--to", help="Folder to write (replaced)."),
    only: str = typer.Option("", help="Comma-separated parts for a quick partial build, e.g. basic,tracker,xray."),
) -> None:
    """Write every answer the hosted website needs as files (same numbers as `nps serve`)."""
    from pathlib import Path

    from nps import site

    m = site.build(Path(to), only=set(only.split(",")) if only else None, log=lambda s: console.print(s))
    console.print(f"Data as of {m['data_as_of']}: {m['files']} files, {m['bytes'] / 1e6:.1f} MB, {m['seconds']} s")


@data_app.command("export")
def data_export() -> None:
    """Write a cleaned, compressed copy of the database to data/share/ (personal tables emptied)."""
    from nps import datashare

    m = datashare.export()
    console.print(f"Wrote data/share/{m['file']}: {m['bytes'] / 1e6:.1f} MB, data as of {m['data_as_of']}, "
                  f"{len(m['months'])} months of holdings")


@data_app.command("publish")
def data_publish(
    remote: str = typer.Option("origin", help="Git remote to push to."),
    push: bool = typer.Option(True, "--push/--no-push", help="Push now, or only prepare the commit and print the command."),
) -> None:
    """Export the database and replace the repo's `data` branch with it (no history kept there)."""
    from nps import datashare

    r = datashare.publish(remote, push)
    console.print(f"Snapshot {r['bytes'] / 1e6:.1f} MB, data as of {r['data_as_of']}, commit {r['commit'][:10]}")
    console.print("Pushed to the data branch." if r["pushed"] else f"Not pushed. To push:\n  {r['push_command']}")


@data_app.command("pull")
def data_pull(force: bool = typer.Option(False, "--force", help="Download even if this copy is already current.")) -> None:
    """Download the newest shared database into data/nps.db (keeps the old one as a backup)."""
    from nps import datashare

    try:
        r = datashare.pull(force=force)
    except RuntimeError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    if r["updated"]:
        console.print(f"Downloaded the shared database: data as of {r['data_as_of']}, exported {r['exported_at']}.")
    else:
        console.print(f"Database already current (data as of {r['data_as_of']}).")


@annotate_app.command("sessions")
def annotate_sessions() -> None:
    """List saved live-annotator sessions (content/sessions) and whether their posts are done."""
    from nps.content import annotate

    rows = annotate.list_sessions()
    if not rows:
        console.print("No sessions yet. Start one with the browser script (README: Live annotator).")
    for r in rows:
        console.print(f"{r['id']}  {r['utterances']} lines, {r['entities']} names  "
                      + ("[green]posts done[/green]" if r["posts_done"] else "posts not made yet"))


@annotate_app.command("posts")
def annotate_posts(
    session_file: str = typer.Argument(..., help="A session log, e.g. content/sessions/2026-11-30-1015-multi-asset.json"),
    style: str = typer.Option(None, help="Card style (see `nps annotate styles`). Default: the one in content/post_style.yaml."),
    format: str = typer.Option("png", "--format", help="png (sharpest) or jpg (smaller files)."),
    size: str = typer.Option(None, help="portrait (4:5 feed), square (1:1) or story (9:16). Default: content/post_style.yaml."),
) -> None:
    """Make the branded card images and the Claude prompt for one session (content/posts/<session id>/).
    Your edits (content/edits/<session id>.json) and brand kit (content/brand.yaml) are applied."""
    from pathlib import Path

    from nps.content import posts

    try:
        res = posts.make_posts(Path(session_file), style=style, fmt=format, size=size)
    except KeyError as e:
        console.print(f"[red]{e.args[0]}[/red]")
        raise typer.Exit(1)
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]Could not read that session: {e}[/red]")
        raise typer.Exit(1)
    for n in res.notes:
        console.print(f"- {n}")
    console.print(f"{len(res.images)} card images ({style or posts.default_style()} style, {size or posts.default_size()}) in {res.folder}")
    console.print("Next: follow prompt_for_claude.md in that folder to write posts.md, then:\n"
                  f"  nps annotate check \"{res.folder}\"")


@annotate_app.command("styles")
def annotate_styles(use: str = typer.Option(None, "--use", help="Make this style the default for posts and the morning routine."),
                    size: str = typer.Option(None, help="With --use: portrait, square or story.")) -> None:
    """List the post-card styles; --use <style> [--size <size>] sets the default (saved in content/post_style.yaml)."""
    from nps.content import card_themes, posts

    if use:
        try:
            posts.set_default_style(use, size)
        except KeyError as e:
            console.print(f"[red]{e.args[0]}[/red]")
            raise typer.Exit(1)
        console.print(f"Default is now [bold]{use}[/bold], {posts.default_size()}. Commit content/post_style.yaml so the morning routine uses it.")
    default = posts.default_style()
    for t in card_themes.THEMES.values():
        mark = "  [green]← default[/green]" if t.id == default else ""
        console.print(f"[bold]{t.id:<12}[/bold] {t.name}: {t.description}{mark}")


@annotate_app.command("examples")
def annotate_examples(
    session_file: str = typer.Option("content/sessions/2026-11-30-1414-multi-asset-october-2026-demo-replay.json",
                                     help="Session to draw the examples from."),
    out: str = typer.Option("docs/post-styles", help="Folder for the example images."),
) -> None:
    """One example strip per style (title, fund, holding and closing cards) for docs/post-styles/."""
    from pathlib import Path

    from nps.content import posts

    paths = posts.style_examples(Path(session_file), Path(out))
    console.print(f"{len(paths)} example images in {out}")


@annotate_app.command("check")
def annotate_check(folder: str = typer.Argument(..., help="A posts folder (content/posts/<session id>) containing posts.md.")) -> None:
    """Check posts.md: every number must be in facts.md; chapters and lengths must be valid. Writes checks.md."""
    from pathlib import Path

    from nps.content import posts

    if not (Path(folder) / "posts.md").exists():
        console.print("[red]No posts.md in that folder yet.[/red]")
        raise typer.Exit(1)
    r = posts.check_posts(Path(folder))
    for n in r["untraced_numbers"]:
        console.print(f"[red]Number not in facts.md: {n}[/red]")
    for n in r["chapter_notes"]:
        console.print(f"[yellow]Chapters: {n}[/yellow]")
    for h in r["missing_sections"]:
        console.print(f"[red]Missing section: {h}[/red]")
    console.print(f"Instagram {r['instagram_chars']} chars, Threads {r['threads_chars']} chars. "
                  + ("[green]All checks passed.[/green]" if r["ok"] else "[red]Fix the items above.[/red]"))
    raise typer.Exit(0 if r["ok"] else 1)


@annotate_app.command("publish")
def annotate_publish(push: bool = typer.Option(True, "--push/--no-push", help="Push to GitHub after committing.")) -> None:
    """Commit new session logs, card edits, brand kit and chosen style (content/) and push them for the 9am routine."""
    import subprocess

    from nps import config

    def git(*a, check=True):
        return subprocess.run(["git", *a], cwd=config.ROOT, capture_output=True, text=True, check=check)

    paths = [p for p in ("content/sessions", "content/edits", "content/brand.yaml", "content/brand", "content/post_style.yaml")
             if (config.ROOT / p).exists()]
    git("add", "--", *paths)
    staged = git("diff", "--cached", "--name-only", "--", *paths).stdout.split()
    if not staged:
        console.print("No new or changed sessions to publish.")
    else:
        git("commit", "-m", f"Live annotator: {len(staged)} session / edit / brand file(s)", "--", *paths)
        console.print(f"Committed {len(staged)} file(s): sessions, card edits, brand kit and chosen style.")
    if push:
        r = git("push", check=False)
        if r.returncode:
            console.print("[red]Push failed.[/red] " + (r.stderr.strip().splitlines() or [""])[-1]
                          + "\nIf it says the remote has new work: run `git pull --rebase` and then this command again.")
            raise typer.Exit(1)
        console.print("Pushed. The morning routine will pick them up.")


@app.command()
def backup(to: str = typer.Option(..., "--to", help="Folder to write the copies into."),
           keep: int = typer.Option(14, help="How many dated copies of each database to keep.")) -> None:
    """Consistent copies of both databases (market data and users' saved work), safe while the site is running."""
    import sqlite3
    from datetime import datetime
    from pathlib import Path

    from nps import config

    out = Path(to).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    for label, url in (("users", config.USER_DATABASE_URL), ("nps", config.DATABASE_URL)):
        if not url.startswith("sqlite:///"):
            console.print(f"[yellow]{label}: not SQLite ({url.split(':')[0]}); use that server's own backup[/yellow]")
            continue
        src_path = url.removeprefix("sqlite:///")
        dest = out / f"{label}_{stamp}.db"
        with sqlite3.connect(src_path) as src, sqlite3.connect(dest) as dst:
            src.backup(dst)  # SQLite's online backup: a consistent snapshot even while the app writes
        console.print(f"{label}: {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
        for old in sorted(out.glob(f"{label}_*.db"))[:-keep]:
            old.unlink()
