"""Analytics API: overlap matrix and pair detail (A3), scheme metrics and market-cap mix (A1/A4).

Same-month rule (C7): everything is for one month in which every compared scheme is loaded.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException

from nps.compute.holding_change import prev_month
from nps.compute.overlap import Holding, is_security, metrics, overlap
from nps.api.holdings import category
from nps.db import DB
from nps.sources.amfi_mcap import class_for_month


def _d(x):
    return x if isinstance(x, date) or x is None else date.fromisoformat(str(x))


def _f(x: Decimal | None, dp: int = 4):
    return None if x is None else float(round(x, dp))


def in_universe(scheme_key: str, universe: str) -> bool:
    """'nps' = pension-fund schemes; 'mf' = mutual funds (manager ids start with 'MF'); 'all' = both."""
    if universe == "all":
        return True
    is_mf = scheme_key.startswith("MF")
    return is_mf if universe == "mf" else not is_mf


def _load(c, t, month: date, schemes: set[str] | None = None, universe: str = "nps"):
    sms = {r.scheme_key: r for r in c.execute(sa.select(t.scheme_month).where(t.scheme_month.c.month == month))
           if (schemes is None and in_universe(r.scheme_key, universe)) or (schemes is not None and r.scheme_key in schemes)}
    rows = c.execute(sa.select(t.holding.c.scheme_key, t.holding.c.instrument_id, t.holding.c.market_value_paise,
                               t.instrument.c.name, t.instrument.c.isin, t.instrument.c.asset_type)
                     .join(t.instrument, t.instrument.c.instrument_id == t.holding.c.instrument_id)
                     .where(t.holding.c.month == month, t.holding.c.scheme_key.in_(list(sms)))).all()
    hs = defaultdict(list)
    for r in rows:
        aum = Decimal(sms[r.scheme_key].aum_paise)
        hs[r.scheme_key].append(Holding(r.instrument_id, r.name, r.isin, r.asset_type, Decimal(r.market_value_paise) / aum * 100))
    return sms, hs


def _months(c, t, universe: str = "nps", chosen: set[str] | None = None):
    sms = [s for s in c.execute(sa.select(t.scheme_month.c.scheme_key, t.scheme_month.c.month)).all()
           if in_universe(s.scheme_key, universe) and (not chosen or s.scheme_key in chosen)]
    by = defaultdict(set)
    for s in sms:
        by[_d(s.month)].add(s.scheme_key)
    allk = {s.scheme_key for s in sms}
    return sorted(by), sorted(m for m, ks in by.items() if ks == allk), by


def router(db_dep) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/analytics")
    def analytics(month: date | None = None, universe: str = "nps", schemes: str = "", pairs: bool = True, db: DB = Depends(db_dep)):
        t = db.t
        with db.engine.connect() as c:
            available = sorted({x.scheme_key for x in c.execute(sa.select(t.scheme_month.c.scheme_key)).all()
                                if in_universe(x.scheme_key, universe)})
            chosen = {k for k in schemes.split(",") if k in available} or set(available)
            months, complete, by = _months(c, t, universe, chosen)
            if not months:
                return {"month": None, "schemes": [], "matrix": []}
            month = month or (complete[-1] if complete else months[-1])
            sms, hs = _load(c, t, month, schemes=chosen)
            prev = prev_month(month)
            aum_prev = {r.scheme_key: r.aum_paise for r in c.execute(sa.select(t.scheme_month).where(t.scheme_month.c.month == prev))}
            m = t.mart_holding_change
            flows = defaultdict(lambda: [Decimal(0), Decimal(0)])
            for x in c.execute(sa.select(m.c.scheme_key, m.c.flow_paise).where(m.c.month == month, m.c.flow_paise.is_not(None))):
                f = Decimal(x.flow_paise)
                flows[x.scheme_key][0 if f > 0 else 1] += abs(f)
            period, caps = class_for_month(c, t, month)
            meta = {x.scheme_key: x for x in c.execute(
                sa.select(t.scheme.c.scheme_key, t.scheme.c.family, t.pension_fund.c.short_name)
                .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))}
        out = []
        for sk, sm in sorted(sms.items()):
            b, s = flows[sk] if sk in flows else (None, None)
            mt = metrics(hs[sk], b, s, Decimal(sm.aum_paise), Decimal(aum_prev[sk]) if sk in aum_prev else None)
            mix = defaultdict(Decimal)
            for h in hs[sk]:
                if not is_security(h):
                    mix["Cash & TREPS"] += h.w
                elif h.asset_type in ("equity", "preference"):
                    mix[caps.get(h.isin, "Not in AMFI list")] += h.w
                else:
                    mix[category(h.asset_type, h.name)] += h.w  # REIT / InvIT, ETFs & funds, gold & silver, liquid
            out.append({"scheme": sk, "pf": meta[sk].short_name if sk in meta else sk, "family": meta[sk].family if sk in meta else "",
                        "as_of": _d(sm.as_of), "aum": sm.aum_paise / 100, "holdings": mt["holdings"], "top10_w": _f(mt["top10_w"]),
                        "hhi": _f(mt["hhi"], 1), "cash_w": _f(mt["cash_w"]), "turnover": _f(mt["turnover"]),
                        "cap_mix": {k: _f(v) for k, v in mix.items()}})
        keys = sorted(sms) if pairs else []  # the all-funds metrics view needs no pairwise matrix
        matrix = []
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                ov = overlap(hs[a], hs[b])
                matrix.append({"a": a, "b": b, "overlap_w": _f(ov["overlap_w"], 2), "common": ov["common"], "jaccard": _f(ov["jaccard"], 3)})
        missing = sorted({s for ks in by.values() for s in ks} - set(sms))
        avail = [{"scheme": k, "pf": (meta[k].short_name if k in meta else k), "family": (meta[k].family if k in meta else "")} for k in available]
        return {"month": month, "universe": universe, "available": avail, "chosen": sorted(chosen),
                "months": months, "complete_months": complete, "cap_list_period": period,
                "missing_schemes": missing, "schemes": out, "matrix": matrix}

    @r.get("/overlap")
    def overlap_pair(a: str, b: str, month: date, db: DB = Depends(db_dep)):
        t = db.t
        with db.engine.connect() as c:
            sms, hs = _load(c, t, month, {a, b})
            if a not in sms or b not in sms:
                raise HTTPException(404, "both schemes must be loaded for this month (same-month rule)")
        ov = overlap(hs[a], hs[b])
        sec_w = lambda hs_: sum((h.w for h in hs_ if is_security(h)), Decimal(0))
        conv = lambda rows: [{k: (_f(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows]
        return {"a": a, "b": b, "month": month, "overlap_w": _f(ov["overlap_w"], 2), "common": ov["common"],
                "only_a": ov["only_a"], "only_b": ov["only_b"], "jaccard": _f(ov["jaccard"], 3),
                # how much of each fund sits in the shared names (its own weights), and its total in securities
                "a_common_w": _f(sum((r["w_a"] for r in ov["common_rows"]), Decimal(0)), 2),
                "b_common_w": _f(sum((r["w_b"] for r in ov["common_rows"]), Decimal(0)), 2),
                "a_sec_w": _f(sec_w(hs[a]), 2), "b_sec_w": _f(sec_w(hs[b]), 2),
                "common_rows": conv(ov["common_rows"]), "only_a_rows": conv(ov["only_a_rows"][:25]),
                "only_b_rows": conv(ov["only_b_rows"][:25])}

    @r.get("/overlap/similar")
    def similar(scheme: str, month: date | None = None, universe: str = "all", db: DB = Depends(db_dep)):
        """Every fund loaded in the same month, ranked by overlap with `scheme` (C7: one month for all)."""
        t = db.t
        with db.engine.connect() as c:
            months = sorted(_d(x.month) for x in c.execute(
                sa.select(t.scheme_month.c.month).where(t.scheme_month.c.scheme_key == scheme)))
            if not months:
                raise HTTPException(404, "scheme not loaded")
            month = month if month in months else months[-1]
            sms, hs = _load(c, t, month, schemes=None, universe=universe)
            if scheme not in sms:  # target outside the chosen universe: still compare it
                s2, h2 = _load(c, t, month, {scheme})
                sms.update(s2)
                hs.update(h2)
        target = hs[scheme]
        rows = []
        for k in sms:
            if k == scheme:
                continue
            ov = overlap(target, hs[k])
            rows.append({"scheme": k, "overlap_w": _f(ov["overlap_w"], 2), "common": ov["common"], "jaccard": _f(ov["jaccard"], 3),
                         "target_in_common_w": _f(sum((r["w_a"] for r in ov["common_rows"]), Decimal(0)), 2)})
        rows.sort(key=lambda r: (-r["overlap_w"], r["scheme"]))
        return {"scheme": scheme, "month": month, "months": months, "universe": universe, "compared": len(rows), "rows": rows}

    return r
