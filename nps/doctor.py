"""`nps doctor`: checks tools, database, folders and reachability of every source."""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import sqlalchemy as sa

from nps import config
from nps.http import PoliteClient, RobotsDisallowed
from nps.sources.registry import SOURCES, Source

OK, WARN, FAIL = "ok", "warn", "fail"


@dataclass
class Check:
    group: str
    name: str
    status: str
    detail: str
    link: str | None = None


# ---------------------------------------------------------------- tools
def _version(cmd: list[str]) -> str | None:
    exe = shutil.which(cmd[0]) or _home_bin(cmd[0])
    if not exe:
        return None
    try:
        out = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=20)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return None


def _home_bin(name: str) -> str | None:
    p = Path.home() / ".local" / "bin" / name
    return str(p) if p.exists() else None


def _major(v: str | None) -> int | None:
    m = re.search(r"(\d+)\.", v or "")
    return int(m.group(1)) if m else None


def check_tools() -> list[Check]:
    out: list[Check] = []
    py = sys.version.split()[0]
    out.append(Check("tools", "Python", OK if sys.version_info[:2] == (3, 12) else FAIL, py))
    for name, cmd, want_major in [
        ("uv", ["uv", "--version"], None),
        ("Node.js", ["node", "--version"], 22),
        ("npm", ["npm", "--version"], None),
        ("git", ["git", "--version"], None),
    ]:
        v = _version(cmd)
        if v is None:
            out.append(Check("tools", name, FAIL, "not found"))
        elif want_major and _major(v.lstrip("v")) != want_major:
            out.append(Check("tools", name, FAIL, f"{v} (need {want_major}.x)"))
        else:
            out.append(Check("tools", name, OK, v))
    return out


# ---------------------------------------------------------------- folders + db
def check_folders() -> list[Check]:
    out = []
    for label, p in [("data/raw", config.RAW_DIR), ("data/quarantine", config.QUARANTINE_DIR), ("reports", config.REPORTS_DIR)]:
        try:
            p.mkdir(parents=True, exist_ok=True)
            probe = p / ".write_probe"
            probe.write_text("x")
            probe.unlink()
            out.append(Check("folders", label, OK, f"writable: {p}"))
        except OSError as e:
            out.append(Check("folders", label, FAIL, str(e)))
    return out


def check_db(url: str | None = None) -> list[Check]:
    from nps.db import make_engine, upgrade

    url = url or config.DATABASE_URL
    out = []
    try:
        upgrade(url)
        engine = make_engine(url)
        with engine.connect() as conn:
            rev = conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
            out.append(Check("database", "Migrations", OK, f"at revision {rev}"))
            if engine.dialect.name == "sqlite":
                mode = conn.execute(sa.text("PRAGMA journal_mode")).scalar()
                out.append(Check("database", "SQLite WAL mode", OK if mode == "wal" else FAIL, f"journal_mode={mode}"))
            user = conn.execute(sa.text("SELECT name FROM app_user WHERE id = 1")).scalar()
            out.append(Check("database", "Seeded local user", OK if user == "local" else FAIL, f"user 1 = {user!r}"))
        safe_url = re.sub(r"//[^@/]+@", "//***@", url)
        out.insert(0, Check("database", "Connect", OK, safe_url))
    except Exception as e:  # report, don't crash the doctor
        out.append(Check("database", "Connect", FAIL, f"{type(e).__name__}: {e}"))
    return out


# ---------------------------------------------------------------- sources
BOT_WALL_HOSTS = ("perfdrive.com", "shieldsquare", "hcaptcha", "challenges.cloudflare.com")


BOT_PAGE_MARKERS = (b"/__verify/fp", b"Fingerprint.start(", b"cf-chl-", b"_Incapsula_Resource", b"perfdrive.com",
                    b"<title>Radware Page</title>")


def is_bot_challenge_page(body: bytes) -> bool:
    head = body[:20_000]
    return any(m in head for m in BOT_PAGE_MARKERS)


def _site(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def classify(src: Source, resp: httpx.Response | None, err: str | None) -> tuple[str, str]:
    if src.url is None:
        return WARN, src.note or "URL not yet known"
    if err:
        return FAIL, err
    assert resp is not None
    code = resp.status_code
    final = str(resp.url)
    size = len(resp.content)
    ctype = resp.headers.get("content-type", "?").split(";")[0]
    msg = f"HTTP {code}, {ctype}, {size:,} bytes"
    final_noq = urlsplit(final)._replace(query="", fragment="")  # queries can carry tokens/IPs
    if final_noq != urlsplit(src.url)._replace(query="", fragment=""):
        msg += f"; redirected to {final_noq.geturl()}"
    if any(m in _site(final) for m in BOT_WALL_HOSTS) or "captcha" in final.lower():
        return FAIL, msg + " (bot-protection challenge; we do not bypass these)"
    if is_bot_challenge_page(resp.content):
        return FAIL, msg + " (page is a browser-fingerprint bot check, not content; we do not bypass these)"
    if code == 200:
        if size < 500:
            return WARN, msg + " (very small page; may need JavaScript)"
        if _site(final) != _site(src.url):
            return WARN, msg + " (moved to another site)"
        return OK, msg
    if code in (401, 403, 429):
        return FAIL, msg + " (blocked or refused for automated clients)"
    return FAIL, msg


def check_sources(client: PoliteClient | None = None) -> list[Check]:
    own = client is None
    client = client or PoliteClient(timeout=20.0, max_retries=1)
    out = []
    try:
        for src in SOURCES:
            resp, err = None, None
            if src.url:
                t0 = time.monotonic()
                try:
                    resp = client.get(src.url)
                except RobotsDisallowed:
                    err = "robots.txt disallows this page for our crawler"
                except httpx.HTTPError as e:
                    err = f"{type(e).__name__}: {e}".strip().rstrip(":")
                elapsed = time.monotonic() - t0
            status, detail = classify(src, resp, err)
            if src.url and not err:
                detail += f", {elapsed:.1f}s"
            out.append(Check(f"sources ({src.kind})", src.name, status, detail, src.url))
    finally:
        if own:
            client.close()
    return out


# ---------------------------------------------------------------- report
ICON = {OK: "✅", WARN: "⚠️", FAIL: "❌"}


def write_html(checks: list[Check], path: Path) -> None:
    rows = []
    for c in checks:
        link = f'<a href="{html.escape(c.link)}">{html.escape(c.link)}</a>' if c.link else ""
        rows.append(
            f"<tr class='{c.status}'><td>{ICON[c.status]}</td><td>{html.escape(c.group)}</td>"
            f"<td>{html.escape(c.name)}</td><td>{html.escape(c.detail)}</td><td>{link}</td></tr>"
        )
    n = {s: sum(c.status == s for c in checks) for s in (OK, WARN, FAIL)}
    stamp = datetime.now().astimezone().strftime("%d %b %Y %H:%M %Z")
    path.write_text(f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>nps doctor</title>
<style>
:root{{--bg:#fff;--fg:#1a1a1a;--mute:#666;--line:#e3e3e3;--warn:#fff7e0;--fail:#fdecec}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151515;--fg:#eee;--mute:#999;--line:#333;--warn:#3a3018;--fail:#3d1d1d}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 -apple-system,system-ui,sans-serif;margin:24px 16px;max-width:1200px}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}}
tr.warn{{background:var(--warn)}}tr.fail{{background:var(--fail)}}.m{{color:var(--mute)}}a{{color:inherit;word-break:break-all}}
</style></head><body>
<h1>nps doctor</h1><p class="m">Run {stamp} · {n[OK]} ok · {n[WARN]} warning · {n[FAIL]} failed</p>
<table><tr><th></th><th>Group</th><th>Check</th><th>Result</th><th>URL</th></tr>{''.join(rows)}</table>
</body></html>""", encoding="utf-8")


def log_run(line: str) -> None:
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with config.RUNS_LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')} {line}\n")


def run(offline: bool = False) -> tuple[list[Check], Path]:
    checks = check_tools() + check_folders() + check_db()
    if not offline:
        checks += check_sources()
    stamp = datetime.now().strftime("%Y-%m-%d")
    path = config.REPORTS_DIR / f"doctor_{stamp}.html"
    write_html(checks, path)
    n = {s: sum(c.status == s for c in checks) for s in (OK, WARN, FAIL)}
    log_run(f"doctor ok={n[OK]} warn={n[WARN]} fail={n[FAIL]} report={path.name}")
    return checks, path
