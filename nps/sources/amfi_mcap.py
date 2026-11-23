"""AMFI 'Categorisation of Large, Mid and Small Cap Stocks' (SEBI circular of 6 Oct 2017).

Published every six months (periods ending 30 Jun and 31 Dec). Point-in-time rule (ours):
a holdings month uses the newest list whose period ended before that month began, so
Jul-Dec 2026 holdings use the list for the six months ended 30 Jun 2026.
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime

import sqlalchemy as sa
from python_calamine import CalamineWorkbook

from nps import raw_store
from nps.db import DB
from nps.http import PoliteClient

PAGE = "https://www.amfiindia.com/otherdata/categorisation-of-stocks"


class LayoutUnknown(ValueError):
    pass


def discover(client: PoliteClient) -> list[tuple[date, str]]:
    resp = client.get(PAGE)
    resp.raise_for_status()
    out = {}
    for url in set(re.findall(r'https?://[^"\'\s\\]+AverageMarketCapitali[^"\'\s\\]+\.xlsx', resp.text)):
        m = re.search(r"(\d{2})(Jun|June|Dec)(\d{4})\.xlsx$", url, re.I)
        if m:
            mon = 6 if m.group(2).lower().startswith("jun") else 12
            out[date(int(m.group(3)), mon, 30 if mon == 6 else 31)] = url
    return sorted(out.items(), reverse=True)


def parse(content: bytes) -> tuple[date | None, list[dict]]:
    wb = CalamineWorkbook.from_filelike(io.BytesIO(content))
    rows = wb.get_sheet_by_name(wb.sheet_names[0]).to_python()
    title = " ".join(str(c) for c in rows[0] if c) if rows else ""
    period = None
    m = re.search(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s*(Jun|June|Dec|December)[a-z]*,?\s*(\d{4})", title, re.I)
    if m:
        period = datetime.strptime(f"{m.group(1)} {m.group(2)[:3]} {m.group(3)}", "%d %b %Y").date()
    hdr = next((i for i, r in enumerate(rows[:10]) if any(str(c).strip().upper() == "ISIN" for c in r)), None)
    if hdr is None:
        raise LayoutUnknown("no header row with ISIN")
    h = [str(c).strip().lower() for c in rows[hdr]]
    try:
        ci = h.index("isin")
        cn = next(j for j, x in enumerate(h) if x.startswith("company"))
        cr = next(j for j, x in enumerate(h) if x.startswith("sr"))
        cc = next(j for j, x in enumerate(h) if x.startswith("categori"))
        ca = next(j for j, x in enumerate(h) if x.startswith("average of all"))
    except (ValueError, StopIteration):
        raise LayoutUnknown(f"header lacks expected columns: {h}") from None
    out = []
    for r in rows[hdr + 1:]:
        isin = str(r[ci]).strip().upper() if ci < len(r) else ""
        cat = str(r[cc]).strip().title() if cc < len(r) else ""
        if not re.fullmatch(r"IN[A-Z0-9]{9}\d", isin) or cat not in ("Large Cap", "Mid Cap", "Small Cap"):
            continue
        try:
            rank = int(float(r[cr]))
        except (TypeError, ValueError):
            continue
        avg = r[ca] if isinstance(r[ca], (int, float)) else None
        out.append({"isin": isin, "rank": rank, "company": str(r[cn]).strip()[:200], "category": cat,
                    "avg_mcap_cr_e2": None if avg is None else int(round(avg * 100))})
    return period, out


def refresh(db: DB, client: PoliteClient, lists: int = 3) -> dict:
    t = db.t
    loaded = []
    for period, url in discover(client)[:lists]:
        with db.engine.connect() as c:
            if c.execute(sa.select(sa.func.count()).select_from(t.market_cap_class).where(
                    t.market_cap_class.c.period_end == period)).scalar():
                continue
        resp = client.get(url)
        resp.raise_for_status()
        stored = raw_store.store(db, "amfi_mcap", resp)
        p2, rows = parse(stored.content)
        if p2 and p2 != period:
            raise LayoutUnknown(f"{url}: file says period {p2}, link says {period}")
        seen = set()
        with db.engine.begin() as c:
            batch = []
            for r in rows:
                if r["isin"] in seen:  # an ISIN listed twice keeps its first (higher) rank
                    continue
                seen.add(r["isin"])
                batch.append(dict(period_end=period, raw_file_id=stored.raw_file_id, **r))
            for i in range(0, len(batch), 2000):
                c.execute(t.market_cap_class.insert(), batch[i:i + 2000])
        loaded.append(f"{period}: {len(seen)} companies")
    return {"amfi_lists_loaded": loaded}


def class_for_month(conn, t, month: date) -> tuple[date | None, dict[str, str]]:
    period = conn.execute(sa.select(sa.func.max(t.market_cap_class.c.period_end)).where(
        t.market_cap_class.c.period_end < month)).scalar()
    if period is None:
        return None, {}
    rows = conn.execute(sa.select(t.market_cap_class.c.isin, t.market_cap_class.c.category).where(
        t.market_cap_class.c.period_end == period)).all()
    return period if isinstance(period, date) else date.fromisoformat(str(period)), dict(rows)
