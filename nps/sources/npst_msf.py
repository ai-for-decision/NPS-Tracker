"""NPS Trust's MSF Asset Allocation List: the official list of Multiple Scheme Framework schemes.

The site pages with ?page=N (0-based); asking past the end repeats the last page with new serial
numbers, so we stop when a page adds no new (PF, scheme) pair.

Category is OUR rule on the published equity band (NPS Trust publishes bands, not categories):
- Equity-oriented: minimum equity >= 80%
- Debt-oriented:   maximum equity <= 25%
- Flexible:        0% - 100% equity
- Hybrid:          anything else
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlalchemy as sa
from selectolax.lexbor import LexborHTMLParser

from nps import raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.sources import npst
from nps.sources.npst_returns import pf_matches

URL = npst.BASE + "msf-asset-allocation"
GENERIC = {"scheme", "fund", "tier", "i", "ii", "nps", "-", "the"}


@dataclass
class MsfRow:
    pf: str
    scheme: str
    equity: str
    fixed_income: str
    alternate: str
    short_term: str
    aum: str


def category(equity_band: str) -> tuple[str, int | None, int | None]:
    m = re.search(r"(\d+)\s*%\s*-\s*(\d+)\s*%", equity_band or "")
    if not m:
        return "Unknown band", None, None
    lo, hi = int(m.group(1)), int(m.group(2))
    if lo >= 80:
        c = "Equity-oriented (min equity ≥ 80%)"
    elif hi <= 25:
        c = "Debt-oriented (max equity ≤ 25%)"
    elif lo == 0 and hi == 100:
        c = "Flexible (0–100% equity)"
    else:
        c = "Hybrid"
    return c, lo, hi


def parse(html: str) -> tuple[list[MsfRow], str | None]:
    t = LexborHTMLParser(html)
    out = []
    for tr in t.css("table tr"):
        cells = [re.sub(r"\s+", " ", td.text(strip=True)) for td in tr.css("td")]
        if len(cells) >= 8 and cells[0].isdigit():
            out.append(MsfRow(cells[1], cells[2], cells[3], cells[4], cells[5], cells[6], cells[7]))
    m = re.search(r"Details as on ([0-9]{1,2} \w+ [0-9]{4})", t.body.text() if t.body else "")
    return out, m.group(1) if m else None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in GENERIC}


def match_variant(row: MsfRow, variants: list) -> list[str]:
    """Codes of variants of the same PF whose NPS Trust label or published name carries the MSF scheme name."""
    hits = []
    want_tokens, want_joined = _tokens(row.scheme), _norm(" ".join(sorted(_tokens(row.scheme), key=row.scheme.lower().find)))
    for v in variants:
        if not pf_matches(row.pf, v.short_name or "", v.pf_name or ""):
            continue
        for text in (v.short_label or "", v.published_name or ""):
            if (want_tokens and want_tokens <= _tokens(text)) or (want_joined and want_joined in _norm(text)):
                hits.append(v.code)
                break
    if len(hits) > 1:  # Tier I vs Tier II: the trailing I / II must agree
        want = _suffix(row.scheme)
        by_code = {v.code: v for v in variants}
        hits = [h for h in hits if _suffix(by_code[h].short_label or by_code[h].published_name or "") == want]
    return hits


def _suffix(s: str) -> str | None:
    m = re.search(r"(?:^|[\s\-])(II|I)\s*$", s.strip(), re.I)
    return m.group(1).upper() if m else None


def refresh(db: DB, client: PoliteClient) -> dict:
    seen: dict[tuple[str, str], MsfRow] = {}
    as_on, raw_id = None, None
    for page in range(0, 10):
        resp = client.get(URL + (f"?page={page}" if page else ""))
        resp.raise_for_status()
        stored = raw_store.store(db, "npst_msf", resp)
        raw_id = raw_id or stored.raw_file_id
        rows, a = parse(resp.text)
        as_on = as_on or a
        new = [r for r in rows if (r.pf.upper(), _norm(r.scheme)) not in seen]
        if not new:
            break
        for r in new:
            seen[(r.pf.upper(), _norm(r.scheme))] = r
    t = db.t
    with db.engine.begin() as c:
        variants = c.execute(sa.select(t.variant.c.code, t.variant.c.short_label, t.variant.c.published_name,
                                       t.pension_fund.c.short_name, t.pension_fund.c.name.label("pf_name"))
                             .join(t.scheme, t.scheme.c.scheme_key == t.variant.c.scheme_key)
                             .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id)).all()
        c.execute(t.msf_variant.delete())
        c.execute(t.msf_scheme.delete())
        unmatched = []
        for r in seen.values():
            cat, lo, hi = category(r.equity)
            mid = c.execute(t.msf_scheme.insert().values(
                pf_label=r.pf, scheme_label=r.scheme, equity_band=r.equity, fixed_income_band=r.fixed_income,
                alternate_band=r.alternate, short_term_band=r.short_term, aum_text=r.aum, equity_min=lo, equity_max=hi,
                category=cat, as_on_text=as_on, raw_file_id=raw_id)).inserted_primary_key[0]
            codes = match_variant(r, variants)
            if not codes:
                unmatched.append(f"{r.pf} / {r.scheme}")
            for code in codes:
                c.execute(t.msf_variant.insert().values(msf_id=mid, code=code))
    return {"msf_schemes": len(seen), "msf_unmatched": unmatched}
