"""Portfolio overlap (A3) and holdings-based metrics (A4). One definition per number.

Weights are value / AUM (same as the tracker). Only real securities count for overlap: instruments
with an ISIN (equity, preference, REIT/InvIT, MF/ETF units). Cash, TREPS, net current assets and
un-itemised MF lines are excluded - every fund holds "TREPS", which is not overlap.

Overlap(a, b) = sum over common securities of min(w_a, w_b)            (0-100%)
Common count, Jaccard = common / union (by count)
Metrics per scheme-month:
- holdings        number of securities (as above)
- top10_w         sum of the 10 largest security weights
- hhi             sum of (w in %)^2 over securities (0-10,000; higher = more concentrated)
- cash_w          weight of cash, TREPS, NCA and un-itemised MF lines
- turnover        min(sum of buys, sum of sells) / average AUM of the two months, from flow ₹ (C2)
                  (the usual portfolio-turnover convention; one month, not annualised)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal



@dataclass(frozen=True)
class Holding:
    instrument_id: int
    name: str
    isin: str | None
    asset_type: str
    w: Decimal  # % of AUM (0-100)


def is_security(h: Holding) -> bool:
    return bool(h.isin) and h.asset_type not in ("treps_repo", "cash_nca")


def overlap(a: list[Holding], b: list[Holding]) -> dict:
    """Ties in the row lists are broken by instrument id, so the order never depends on set or row order."""
    wa = {h.instrument_id: h for h in a if is_security(h)}
    wb = {h.instrument_id: h for h in b if is_security(h)}
    common = wa.keys() & wb.keys()
    ov = sum((min(wa[i].w, wb[i].w) for i in common), Decimal(0))
    union = len(wa.keys() | wb.keys())
    return {
        "overlap_w": ov,
        "common": len(common),
        "only_a": len(wa.keys() - wb.keys()),
        "only_b": len(wb.keys() - wa.keys()),
        "jaccard": Decimal(len(common)) / Decimal(union) if union else Decimal(0),
        "common_rows": sorted(({"instrument_id": i, "name": wa[i].name, "isin": wa[i].isin, "w_a": wa[i].w, "w_b": wb[i].w,
                                "min_w": min(wa[i].w, wb[i].w)} for i in common), key=lambda r: (-r["min_w"], r["instrument_id"])),
        "only_a_rows": sorted(({"instrument_id": i, "name": wa[i].name, "isin": wa[i].isin, "w": wa[i].w}
                               for i in wa.keys() - wb.keys()), key=lambda r: (-r["w"], r["instrument_id"])),
        "only_b_rows": sorted(({"instrument_id": i, "name": wb[i].name, "isin": wb[i].isin, "w": wb[i].w}
                               for i in wb.keys() - wa.keys()), key=lambda r: (-r["w"], r["instrument_id"])),
    }


def metrics(hs: list[Holding], buys: Decimal | None, sells: Decimal | None, aum: Decimal, aum_prev: Decimal | None) -> dict:
    sec = sorted((h.w for h in hs if is_security(h)), reverse=True)
    out = {
        "holdings": len(sec),
        "top10_w": sum(sec[:10], Decimal(0)),
        "hhi": sum((w * w for w in sec), Decimal(0)),
        "cash_w": sum((h.w for h in hs if not is_security(h)), Decimal(0)),
        "turnover": None,
    }
    if buys is not None and sells is not None and aum_prev:
        out["turnover"] = min(buys, sells) / ((aum + aum_prev) / 2) * 100
    return out
