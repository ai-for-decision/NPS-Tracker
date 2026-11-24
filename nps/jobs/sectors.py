"""Nifty sector reference data from mutual-fund monthly disclosures already in the raw store.

Why this source: NSE (niftyindices.com, nseindia.com) does not answer our identified, polite client
(connection stalls / is reset), and we do not disguise the tool (CLAUDE.md rule 7). SEBI requires every
ETF and index fund to publish its full portfolio each month, so:

- an ETF / index fund tracking "Nifty Bank" lists the Nifty Bank constituents at that month-end
  -> index_member (point in time, one row per index x month-end x ISIN);
- every MF sheet writes SEBI's uniform industry next to each stock ("Banks", "IT - Software", ...)
  -> security_industry (newest month wins; within a month the most frequent spelling wins).

Each raw file is scanned once (reference_file_done). Deterministic: no guessing, nothing is filled in.
"""

from __future__ import annotations

import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import sqlalchemy as sa
from python_calamine import CalamineWorkbook

from nps import config
from nps.db import DB
from nps.parsers import mf_portfolio
from nps.parsers.mf_portfolio import AS_OF, NEVER
from nps.parsers.pf_sheet import LayoutUnknown, isin_valid, read

JOB = "sectors/1"

# Title of a tracking fund's sheet -> the Nifty index it tracks. Order matters (Private / PSU Bank before Bank).
INDEX_TITLES: list[tuple[str, re.Pattern]] = [
    ("Nifty Private Bank", re.compile(r"\bnifty\s+private\s+bank\b", re.I)),
    ("Nifty PSU Bank", re.compile(r"\bnifty\s+psu\s+bank\b", re.I)),
    ("Nifty Bank", re.compile(r"\bnifty\s+bank\b", re.I)),
    ("Nifty Financial Services", re.compile(r"\bnifty\s+financial\s+services\b(?!\s*(ex|25|-\s*ex))", re.I)),
    ("Nifty IT", re.compile(r"\bnifty\s+it\b", re.I)),
    ("Nifty FMCG", re.compile(r"\bnifty\s+fmcg\b", re.I)),
    ("Nifty Pharma", re.compile(r"\bnifty\s+pharma\b", re.I)),
    ("Nifty Healthcare", re.compile(r"\bnifty\s+health\s*care\b(?!\s+(ex|index\s+ex))", re.I)),
    ("Nifty Auto", re.compile(r"\bnifty\s+auto\b", re.I)),
    ("Nifty Metal", re.compile(r"\bnifty\s+metal\b", re.I)),
    ("Nifty Realty", re.compile(r"\bnifty\s+realty\b", re.I)),
    ("Nifty Oil & Gas", re.compile(r"\bnifty\s+oil\s*(&|and)\s*gas\b", re.I)),
    ("Nifty Energy", re.compile(r"\bnifty\s+energy\b", re.I)),
    ("Nifty Media", re.compile(r"\bnifty\s+media\b", re.I)),
    ("Nifty Consumer Durables", re.compile(r"\bnifty\s+consumer\s+durables\b", re.I)),
    ("Nifty Chemicals", re.compile(r"\bnifty\s+chemicals\b", re.I)),
]
NOT_A_TRACKER = re.compile(r"\bfof\b|fund\s+of\s+funds?|equal\s+weight|\bex[\s-]+bank", re.I)
RATING_LIKE = re.compile(r"^(crisil|icra|care|ind|fitch|brickwork|acuite|sov|sovereign|a1\+|aaa|aa|unrated)\b"
                         r"|^(not applicable|n\.?a\.?|nil|-+)$", re.I)  # ratings and placeholders are not industries


def is_equity_isin(isin: str) -> bool:
    """Indian equity shares: issuer type E, security type 01 (e.g. INE040A01034)."""
    return len(isin) == 12 and isin.startswith("INE") and isin[7:9] == "01" and isin_valid(isin)


def tracked_index(title: str) -> str | None:
    if NOT_A_TRACKER.search(title):
        return None
    for name, pat in INDEX_TITLES:
        if pat.search(title):
            return name
    return None


@dataclass
class ScanResult:
    files: int = 0
    sheets: int = 0
    members: dict = field(default_factory=lambda: defaultdict(set))  # (index, as_of) -> {isin}
    industries: int = 0
    conflicts: list[str] = field(default_factory=list)


def scan_workbook(content: bytes) -> tuple[list[dict], list[dict], int]:
    """(index member rows, industry observations, sheets read) from one MF disclosure workbook."""
    members, inds, n = [], [], 0
    candidates = []
    for _member, data in mf_portfolio.workbooks(content):  # DSP / UTI publish zips; UTI stacks schemes in one sheet
        try:
            candidates += mf_portfolio.sheets(CalamineWorkbook.from_filelike(io.BytesIO(data)))
        except Exception:
            continue
    for name, rows in candidates:
        try:
            ps = read(name, rows, AS_OF, NEVER, NEVER)
        except (LayoutUnknown, ValueError, IndexError, TypeError):
            continue
        n += 1
        title = " ".join(str(c) for r in rows[:6] for c in r if c not in (None, ""))
        idx = tracked_index(title)
        gw = ps.grand_total.weight
        wmul = Decimal(100) if gw is not None and abs(gw - 1) < Decimal("0.05") else Decimal(1)
        for p in ps.positions:
            isin = (p.raw_isin or "").strip().upper()
            if not is_equity_isin(isin):
                continue
            ind = (p.industry or p.rating or "").strip()
            ind = re.sub(r"\s+", " ", ind)
            if ind and not RATING_LIKE.search(ind):
                inds.append({"isin": isin, "industry": ind, "as_of": ps.as_of})
            if idx:
                members.append({"index_name": idx, "as_of": ps.as_of, "isin": isin, "company": p.raw_name.strip()[:200],
                                "weight_e6": None if p.weight is None else int((p.weight * wmul * 1_000_000).to_integral_value()),
                                "source_scheme": re.sub(r"\s+", " ", title)[:200]})
    return members, inds, n


def refresh(db: DB) -> dict:
    t = db.t
    with db.engine.connect() as c:
        done = {x for (x,) in c.execute(sa.select(t.reference_file_done.c.raw_file_id).where(t.reference_file_done.c.job == JOB))}
        files = c.execute(sa.select(t.raw_file.c.id, t.raw_file.c.path).where(t.raw_file.c.source.like("mf\\_%", escape="\\"))
                          .order_by(t.raw_file.c.id)).all()
        cur = {x.isin: x for x in c.execute(sa.select(t.security_industry))}
    todo = [f for f in files if f.id not in done and re.search(r"\.(xlsx?|xlsm|zip)$", f.path, re.I)]
    res = ScanResult()
    obs: dict[str, dict[date, Counter]] = defaultdict(lambda: defaultdict(Counter))  # counted case-blind
    spelling: dict[str, Counter] = defaultdict(Counter)  # case-folded industry -> spellings seen
    obs_file: dict[tuple[str, date], int] = {}
    for f in todo:
        path = config.RAW_DIR / f.path
        if not path.exists():
            continue
        members, inds, n = scan_workbook(path.read_bytes())
        res.files += 1
        res.sheets += n
        with db.engine.begin() as c:
            seen = set()
            for m in members:
                k = (m["index_name"], m["as_of"], m["isin"])
                if k in seen:
                    continue
                seen.add(k)
                exists = c.execute(sa.select(sa.func.count()).select_from(t.index_member).where(
                    t.index_member.c.index_name == k[0], t.index_member.c.as_of == k[1], t.index_member.c.isin == k[2])).scalar()
                if not exists:
                    c.execute(t.index_member.insert().values(raw_file_id=f.id, **m))
                    res.members[(k[0], k[1])].add(k[2])
            c.execute(t.reference_file_done.insert().values(raw_file_id=f.id, job=JOB, sheets=n))
        for o in inds:
            obs[o["isin"]][o["as_of"]][o["industry"].casefold()] += 1
            spelling[o["industry"].casefold()][o["industry"]] += 1
            obs_file.setdefault((o["isin"], o["as_of"]), f.id)
    # newest month wins; within it, the most frequent industry, case-blind (ties: alphabetical, so runs repeat)
    with db.engine.begin() as c:
        for isin, by_month in obs.items():
            d = max(by_month)
            cnt = by_month[d]
            top = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))
            ind, n = top[0]
            ind = sorted(spelling[ind].items(), key=lambda kv: (-kv[1], kv[0]))[0][0]  # most common spelling overall
            if len(top) > 1:
                res.conflicts.append(f"{isin} {d}: " + ", ".join(f"{k} x{v}" for k, v in top))
            old = cur.get(isin)
            asof_old = None if old is None else old.as_of if isinstance(old.as_of, date) else date.fromisoformat(str(old.as_of))
            if old is None:
                c.execute(t.security_industry.insert().values(isin=isin, industry=ind, as_of=d, sources=n, raw_file_id=obs_file[(isin, d)]))
            elif d >= asof_old:
                c.execute(t.security_industry.update().where(t.security_industry.c.isin == isin)
                          .values(industry=ind, as_of=d, sources=n, raw_file_id=obs_file[(isin, d)]))
            res.industries += 1
    return {"sector_files_scanned": res.files, "sector_sheets_read": res.sheets,
            "index_lists_added": sorted(f"{k[0]} {k[1]}: {len(v)}" for k, v in res.members.items()),
            "industries_seen": res.industries, "industry_conflicts": len(res.conflicts), "industry_conflict_examples": res.conflicts[:5]}
