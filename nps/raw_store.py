"""Keep every fetched file: data/raw/<source>/<yyyy-mm>/<sha256>.<ext>, one DB row per unique file."""

from __future__ import annotations

import hashlib
import mimetypes
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx
import sqlalchemy as sa

from nps import config
from nps.db import DB


@dataclass
class Stored:
    raw_file_id: int
    sha256: str
    path: Path
    is_new: bool
    content: bytes


def _ext(url: str, content_type: str | None, disposition: str | None) -> str:
    for hint in (disposition or "", url.split("?")[0]):
        if "." in hint.rsplit("/", 1)[-1]:
            ext = hint.rsplit(".", 1)[-1].strip('"; ').lower()
            if 1 <= len(ext) <= 5 and ext.isalnum():
                return ext
    guess = mimetypes.guess_extension((content_type or "").split(";")[0].strip()) or ".bin"
    return guess.lstrip(".")


def store(db: DB, source: str, resp: httpx.Response) -> Stored:
    """Save the response body (dedupe by SHA-256) and log the fetch."""
    body = resp.content
    sha = hashlib.sha256(body).hexdigest()
    url = str(resp.request.url) if resp.request else str(resp.url)
    t = db.t
    with db.engine.begin() as conn:
        row = conn.execute(sa.select(t.raw_file.c.id, t.raw_file.c.path).where(t.raw_file.c.sha256 == sha)).first()
        is_new = row is None
        if is_new:
            ext = _ext(url, resp.headers.get("content-type"), resp.headers.get("content-disposition"))
            rel = Path(source) / datetime.now(timezone.utc).strftime("%Y-%m") / f"{sha}.{ext}"
            path = config.RAW_DIR / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_bytes(body)
            raw_id = conn.execute(
                t.raw_file.insert().values(
                    sha256=sha, source=source, path=str(rel), bytes=len(body),
                    content_type=resp.headers.get("content-type"), first_url=url,
                )
            ).inserted_primary_key[0]
        else:
            raw_id, rel = row.id, Path(row.path)
            path = config.RAW_DIR / rel
        conn.execute(
            t.fetch_log.insert().values(
                source=source, url=url, http_status=resp.status_code, raw_file_id=raw_id,
                etag=resp.headers.get("etag"), last_modified=resp.headers.get("last-modified"),
            )
        )
    return Stored(raw_id, sha, path, is_new, body)


def log_failure(db: DB, source: str, url: str, status: int | None, error: str) -> None:
    with db.engine.begin() as conn:
        conn.execute(db.t.fetch_log.insert().values(source=source, url=url, http_status=status, error=error[:2000]))


def quarantine(db: DB, source: str, raw_file_id: int | None, reason: str) -> None:
    with db.engine.begin() as conn:
        exists = conn.execute(
            sa.select(db.t.quarantine.c.id).where(
                db.t.quarantine.c.raw_file_id == raw_file_id, db.t.quarantine.c.reason == reason,
                db.t.quarantine.c.resolved_at.is_(None),
            )
        ).first()
        if not exists:
            conn.execute(db.t.quarantine.insert().values(source=source, raw_file_id=raw_file_id, reason=reason))
