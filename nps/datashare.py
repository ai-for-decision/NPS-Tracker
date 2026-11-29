"""Share the database through GitHub: a cleaned, compressed copy on the repo's `data` branch.

  nps data export   -> data/share/nps.db.gz + manifest.json (personal tables emptied)
  nps data publish  -> export, then replace the `data` branch with one commit holding just that copy
  nps data pull     -> download the newest copy into data/nps.db (used by Codespaces and the GitHub refresh)

The `data` branch never keeps history: each publish is a single new commit, force-pushed, so the repository
does not grow by tens of MB every month. Code lives on `main`; data never goes there.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from nps import config

BRANCH = "data"
DB_NAME = "nps.db.gz"
MANIFEST = "manifest.json"
VERSION_FILE = ".data_version"  # in DATA_DIR: sha256 of the copy last pulled
# User-owned tables (CLAUDE.md section 5): never shared. The seeded local user row stays so the app works.
PERSONAL_TABLES = ("saved_screen", "watchlist_item", "watchlist", "portfolio", "alert_subscription")


def _db_path() -> Path:
    url = config.DATABASE_URL
    if not url.startswith("sqlite:///"):
        raise RuntimeError("Sharing works with the SQLite database only.")
    return Path(url.removeprefix("sqlite:///"))


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def export(out_dir: Path | None = None) -> dict:
    """Write a cleaned, compressed copy of the database and a manifest. Returns the manifest."""
    src = _db_path()
    if not src.exists():
        raise FileNotFoundError(f"No database at {src}")
    out_dir = out_dir or config.DATA_DIR / "share"
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "nps.db"
        with sqlite3.connect(src) as s, sqlite3.connect(copy) as d:
            s.backup(d)  # consistent copy even while the app has the database open
        con = sqlite3.connect(copy)
        try:
            have = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
            for t in PERSONAL_TABLES:
                if t in have:
                    con.execute(f"delete from {t}")  # names are fixed above, never user input
            con.commit()
            info = {
                "data_as_of": _one(con, "select max(as_of) from mart_variant_return") if "mart_variant_return" in have else None,
                "months": [r[0] for r in con.execute("select distinct month from scheme_month order by month")] if "scheme_month" in have else [],
                "schemes_with_holdings": _one(con, "select count(distinct scheme_key) from scheme_month") if "scheme_month" in have else 0,
            }
            con.execute("vacuum")
        finally:
            con.close()
        gz = out_dir / DB_NAME
        with copy.open("rb") as f, gz.open("wb") as raw, gzip.GzipFile(filename="nps.db", mode="wb", fileobj=raw, mtime=0) as g:
            shutil.copyfileobj(f, g)
    manifest = {"file": DB_NAME, "sha256": _sha(gz), "bytes": gz.stat().st_size,
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "emptied_tables": list(PERSONAL_TABLES), **info}
    (out_dir / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def _one(con, sql):
    r = con.execute(sql).fetchone()
    return r[0] if r else None


def _git(*args: str, cwd: Path = config.ROOT, env: dict | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}).stdout.strip()


_README = """# Data snapshot (do not edit)

This branch holds only the latest cleaned copy of the tracker's database. It is replaced on every
refresh, so it has no history. The code is on `main`.

- `nps.db.gz`: SQLite database, gzip-compressed. Personal tables are emptied.
- `manifest.json`: checksum, size, months included and when it was exported.

Get it into a checkout with `nps data pull` (Codespaces does this automatically).
"""


def commit_snapshot(out_dir: Path, manifest: dict, cwd: Path = config.ROOT) -> str:
    """Make a parentless commit holding the snapshot files, without touching the working tree. Returns its id."""
    blobs = {}
    readme = out_dir / "README.md"
    readme.write_text(_README, encoding="utf-8")
    for name in (DB_NAME, MANIFEST, "README.md"):
        blobs[name] = _git("hash-object", "-w", str(out_dir / name), cwd=cwd)
    tree_spec = "".join(f"100644 blob {sha}\t{name}\n" for name, sha in sorted(blobs.items()))
    tree = subprocess.run(["git", "mktree"], cwd=cwd, input=tree_spec, check=True, capture_output=True, text=True).stdout.strip()
    msg = f"Data snapshot {manifest['exported_at']} (data as of {manifest.get('data_as_of')})"
    ident = {"GIT_AUTHOR_NAME": "NPS data", "GIT_AUTHOR_EMAIL": "nps-data@users.noreply.github.com",
             "GIT_COMMITTER_NAME": "NPS data", "GIT_COMMITTER_EMAIL": "nps-data@users.noreply.github.com"}
    return _git("commit-tree", tree, "-m", msg, cwd=cwd, env=ident)


def publish(remote: str = "origin", push: bool = True) -> dict:
    """Export, commit to the data branch (replacing it), and push. Returns manifest + commit + push command."""
    out = config.DATA_DIR / "share"
    manifest = export(out)
    commit = commit_snapshot(out, manifest)
    cmd = ["git", "push", "--force", remote, f"{commit}:refs/heads/{BRANCH}"]
    result = {**manifest, "commit": commit, "push_command": " ".join(cmd), "pushed": False}
    if push:
        subprocess.run(cmd, cwd=config.ROOT, check=True)
        result["pushed"] = True
    return result


def default_url() -> str:
    """Where the snapshot is downloaded from: NPS_DATA_URL, else the GitHub repo `origin` points to."""
    if os.environ.get("NPS_DATA_URL"):
        return os.environ["NPS_DATA_URL"].rstrip("/")
    remote = _git("remote", "get-url", "origin")
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", remote)
    if not m:
        raise RuntimeError(f"origin ({remote}) is not a GitHub repository; set NPS_DATA_URL")
    return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{BRANCH}"


def pull(base_url: str | None = None, force: bool = False, client=None) -> dict:
    """Download the newest snapshot into data/nps.db if it differs from what we have. The previous database is
    kept as nps.db.bak-before-pull. Checks the checksum before replacing anything."""
    import httpx

    base = (base_url or default_url()).rstrip("/")
    own = client is None
    client = client or httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": config.USER_AGENT})
    try:
        r = client.get(f"{base}/{MANIFEST}")
        if r.status_code == 404:
            raise RuntimeError(f"No data snapshot published yet at {base} (run `nps data publish` on the computer with the data).")
        r.raise_for_status()
        manifest = r.json()
        db = _db_path()
        version = config.DATA_DIR / VERSION_FILE
        have = version.read_text().strip() if version.exists() else None
        if not force and db.exists() and have == manifest["sha256"]:
            return {**manifest, "updated": False, "reason": "already up to date"}
        if not force and db.exists() and have is None:
            # This database was not downloaded: it is an original (e.g. the Mac that fetches the data). Never replace it.
            raise RuntimeError("This computer's database is an original, not a downloaded copy, so it was left alone. "
                               "Use --force only if you really want to replace it with the shared copy.")
        g = client.get(f"{base}/{manifest['file']}")
        g.raise_for_status()
    finally:
        if own:
            client.close()
    if hashlib.sha256(g.content).hexdigest() != manifest["sha256"]:
        raise RuntimeError("Downloaded data does not match its checksum; nothing was changed. Try again in a few minutes.")
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = db.with_suffix(".db.download")
    tmp.write_bytes(gzip.decompress(g.content))
    if db.exists():
        with sqlite3.connect(db) as s, sqlite3.connect(db.with_name(db.name + ".bak-before-pull")) as d:
            s.backup(d)  # includes anything still in the write-ahead log
        for side in (db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
            side.unlink(missing_ok=True)
    tmp.replace(db)
    version.write_text(manifest["sha256"] + "\n")
    return {**manifest, "updated": True}
