"""Inbox: portfolio files saved by hand into ~/NPS Inbox are identified, checked and loaded automatically.

For sites that block automated access (Kotak, SBI, UTI, HDFC, Tata) the operator saves the monthly file
here; everything after that is the normal pipeline:
1. wait until the file has finished downloading (size stable; partial-download names skipped)
2. keep a copy in the raw store (SHA-256), exactly like a fetched file
3. identify the fund from the file's own "Name of the Pension Fund" label (never from the file name),
   or a mutual-fund demo scheme by its sheet title
4. parse, run the C8 load gates, load (or quarantine with the reason)
5. move the file to processed/ or needs-attention/ (with a .txt note saying why) and notify
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import httpx
from python_calamine import CalamineWorkbook

from nps import config, raw_store
from nps.db import DB
from nps.jobs.holdings import LoadSummary, load_file, load_parsed
from nps.parsers import mf_portfolio
from nps.parsers.pf_portfolio import FUND_PATTERNS
from nps.parsers.pf_sheet import LayoutUnknown

EXTS = {".xls", ".xlsx", ".xlsm", ".xlsb"}
PARTIAL = re.compile(r"(\.crdownload|\.download|\.part|\.tmp)$|^~\$|^\.", re.I)
FAMILY = "SCHEME E - TIER I"


@dataclass
class InboxResult:
    loaded: list[str] = field(default_factory=list)
    already: list[str] = field(default_factory=list)
    attention: list[str] = field(default_factory=list)


def _stable(p: Path, wait: float = 2.0) -> bool:
    try:
        a = p.stat().st_size
        time.sleep(wait)
        return a > 0 and a == p.stat().st_size
    except FileNotFoundError:
        return False


def identify(content: bytes) -> tuple[str, str] | None:
    """('pf', key) from the 'Name of the Pension Fund' label, or ('mf', key) from a demo fund's sheet title."""
    try:
        wb = CalamineWorkbook.from_filelike(io.BytesIO(content))
    except Exception:
        return None
    labels = []
    for name in wb.sheet_names[:4]:
        for r in wb.get_sheet_by_name(name).to_python()[:20]:
            text = " ".join(str(x) for x in r if x not in ("", None))
            if re.search(r"name of (the )?pension fund", text, re.I):
                labels.append(text)
    hits = {pf for t in labels for pf, pat in FUND_PATTERNS if pat.search(t)}
    if len(hits) == 1:
        return "pf", hits.pop()
    if len(hits) > 1:
        return None
    return "mf?", ""  # decided against the funds set up in the DB (see ingest)


def _move(p: Path, sub: str, note: str | None = None) -> Path:
    dest_dir = p.parent / sub
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / f"{datetime.now():%Y%m%d-%H%M%S} {p.name}"
    shutil.move(str(p), dest)
    if note:
        dest.with_suffix(dest.suffix + ".txt").write_text(note + "\n", encoding="utf-8")
    return dest


def ingest(db: DB, inbox: Path | None = None) -> InboxResult:
    inbox = inbox or config.INBOX_DIR
    inbox.mkdir(parents=True, exist_ok=True)
    res = InboxResult()
    for p in sorted(inbox.iterdir()):
        if not p.is_file() or PARTIAL.search(p.name) or p.suffix.lower() not in EXTS or not _stable(p):
            continue
        content = p.read_bytes()
        resp = httpx.Response(200, content=content, request=httpx.Request("GET", p.as_uri()),
                              headers={"content-type": "application/octet-stream"})
        who = identify(content)
        mf_hits = []
        if who and who[0] == "mf?":
            from nps.jobs import mf as mfjob

            for a, sk, fam, pat in mfjob.known_schemes(db):
                try:
                    mf_portfolio.parse(content, pat)
                    mf_hits.append((a, sk, fam, pat))
                except LayoutUnknown:
                    continue
            who = ("mf", mf_hits[0][0].key) if mf_hits and len({h[0].key for h in mf_hits}) == 1 else None
        stored = raw_store.store(db, f"inbox_{who[1]}" if who else "inbox_unknown", resp)
        if who is None:
            why = "Could not tell which fund this file belongs to (no recognised 'Name of the Pension Fund' label or fund sheet)."
            raw_store.quarantine(db, "inbox", stored.raw_file_id, f"{p.name}: {why}")
            _move(p, "needs-attention", why)
            res.attention.append(f"{p.name}: {why}")
            continue
        s = LoadSummary()
        kind, key = who
        try:
            if kind == "pf":
                load_file(db, key, stored, FAMILY, s)
            else:
                for a, sk, fam, pat in mf_hits:  # an all-schemes workbook loads every fund we follow in it
                    load_parsed(db, a.key, a.key, stored, sk, fam, mf_portfolio.parse(content, pat), mf_portfolio.PARSER_VERSION, s)
        except LayoutUnknown as e:
            s.quarantined.append(f"layout: {e}")
        if s.quarantined:
            why = "; ".join(s.quarantined)
            _move(p, "needs-attention", why)
            res.attention.append(f"{p.name} ({key}): {why}")
        else:
            _move(p, "processed")
            (res.loaded if s.loaded else res.already).extend(s.loaded or [f"{key}: {p.name} (already loaded)"])
    return res


def notify(title: str, message: str) -> None:
    """macOS desktop notification (no-op elsewhere)."""
    try:
        msg = message.replace('"', "'")[:240]
        subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "{title}"'],
                       check=False, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
