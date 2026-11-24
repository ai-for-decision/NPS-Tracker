"""Exposure API: company view (who holds a company, month by month) and the investor look-through.

Company view: rows come from mart_holding_change, so shares, value, weight, flow and status use the
same definitions as the tracker. Totals for a month add up only the schemes loaded that month, and
the response says how many that is (same-month rule, C7).
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException

from nps.api.analytics import in_universe
from nps.api.holdings import category
from nps.compute.lookthrough import concentration, exposures
from nps.compute.overlap import Holding, overlap
from nps.compute.sectors import SectorBook
from nps.db import DB
from nps.sources.amfi_mcap import class_for_month

SECURITY = ("equity", "preference", "reit_invit", "mf_unit", "unclassified", "foreign_equity", "foreign_fund")


def _d(x):
    return x if isinstance(x, date) or x is None else date.fromisoformat(str(x))


def _f(x, dp=4):
    return None if x is None else float(round(Decimal(x), dp))


def router(db_dep, current_user) -> APIRouter:
    r = APIRouter(prefix="/api")

    # ------------------------------------------------------------------ company search
    @r.get("/company/search")
    def search(q: str = "", universe: str = "nps", limit: int = 20, db: DB = Depends(db_dep)):
        t = db.t
        m = t.mart_holding_change
        words = [w for w in q.lower().split() if w]
        with db.engine.connect() as c:
            latest = c.execute(sa.select(sa.func.max(m.c.month))).scalar()
            rows = c.execute(
                sa.select(t.instrument.c.instrument_id, t.instrument.c.name, t.instrument.c.isin, t.instrument.c.industry,
                          t.instrument.c.asset_type, m.c.scheme_key, m.c.month, m.c.v_paise)
                .join(m, m.c.instrument_id == t.instrument.c.instrument_id)
                .where(t.instrument.c.asset_type.in_(SECURITY), t.instrument.c.isin.is_not(None), m.c.v_paise > 0)).all()
        agg: dict[int, dict] = {}
        for x in rows:
            if not in_universe(x.scheme_key, universe):
                continue
            hay = f"{x.name} {x.isin} {x.industry or ''}".lower()
            if words and not all(w in hay for w in words):
                continue
            a = agg.setdefault(x.instrument_id, {"instrument_id": x.instrument_id, "name": x.name, "isin": x.isin,
                                                 "industry": x.industry, "category": category(x.asset_type, x.name),
                                                 "schemes": set(), "value": 0, "last_month": None})
            mo = _d(x.month)
            if a["last_month"] is None or mo > a["last_month"]:
                a["last_month"], a["schemes"], a["value"] = mo, set(), 0
            if mo == a["last_month"]:
                a["schemes"].add(x.scheme_key)
                a["value"] += x.v_paise
        out = sorted(agg.values(), key=lambda a: -a["value"])[: max(1, min(limit, 100))]
        return [{**{k: v for k, v in a.items() if k not in ("schemes", "value")}, "holders": len(a["schemes"]),
                 "value": a["value"] / 100} for a in out]

    # ------------------------------------------------------------------ company view
    @r.get("/company/{instrument_id}")
    def company(instrument_id: int, months: int = 4, universe: str = "nps", db: DB = Depends(db_dep)):
        t = db.t
        m = t.mart_holding_change
        months = max(1, min(months, 24))
        with db.engine.connect() as c:
            inst = c.execute(sa.select(t.instrument).where(t.instrument.c.instrument_id == instrument_id)).first()
            if inst is None:
                raise HTTPException(404, "unknown instrument")
            sms = [x for x in c.execute(sa.select(t.scheme_month)).all() if in_universe(x.scheme_key, universe)]
            all_months = sorted({_d(x.month) for x in sms})[-months:]
            loaded = defaultdict(set)
            aum = {}
            for x in sms:
                loaded[_d(x.month)].add(x.scheme_key)
                aum[(x.scheme_key, _d(x.month))] = x.aum_paise
            rows = c.execute(sa.select(m).where(m.c.instrument_id == instrument_id, m.c.month.in_(all_months))).all()
            meta = {x.scheme_key: x for x in c.execute(
                sa.select(t.scheme.c.scheme_key, t.scheme.c.family, t.pension_fund.c.short_name, t.pension_fund.c.name)
                .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))}
            cap_period, caps = class_for_month(c, t, all_months[-1]) if all_months else (None, {})
            sec = SectorBook(c, t).of(inst.isin).as_dict() if inst.asset_type in ("equity", "preference") else {}
        rows = [x for x in rows if in_universe(x.scheme_key, universe)]
        by_scheme: dict[str, dict] = {}
        totals = {mo.isoformat(): {"shares": 0.0, "value": 0.0, "holders": 0, "buyers": 0, "sellers": 0, "net_flow": 0.0,
                                   "schemes_loaded": len(loaded[mo]), "price": None} for mo in all_months}
        for x in rows:
            mo = _d(x.month).isoformat()
            sm = meta.get(x.scheme_key)
            it = by_scheme.setdefault(x.scheme_key, {
                "scheme": x.scheme_key, "pf": (sm.short_name or sm.name) if sm else x.scheme_key,
                "family": sm.family if sm else "", "cells": {}})
            q = None if x.q_e3 is None else x.q_e3 / 1000
            q_prev = None if x.q_prev_e3 is None else x.q_prev_e3 / 1000
            it["cells"][mo] = {
                "q": q, "q_prev": q_prev, "v": x.v_paise / 100, "w": x.w_e6 / 1_000_000, "status": x.status,
                "negligible_base": bool(x.negligible_base),
                "dq": None if x.dq_e3 is None else x.dq_e3 / 1000, "dq_pct": None if x.dq_pct_e4 is None else x.dq_pct_e4 / 10_000,
                "flow": None if x.flow_paise is None else x.flow_paise / 100,
                "aum": (aum.get((x.scheme_key, _d(x.month))) or 0) / 100,
            }
            tt = totals[mo]
            if x.v_paise > 0:
                tt["holders"] += 1
                tt["shares"] += q or 0
                tt["value"] += x.v_paise / 100
                if x.price_e4 and tt["price"] is None:
                    tt["price"] = x.price_e4 / 10_000
            if x.flow_paise:
                tt["net_flow"] += x.flow_paise / 100
                tt["buyers" if x.flow_paise > 0 else "sellers"] += 1
        # like-for-like: only schemes loaded in every month shown, so month-to-month totals are comparable
        common = set.intersection(*(loaded[mo] for mo in all_months)) if all_months else set()
        like = {mo.isoformat(): {"shares": 0.0, "value": 0.0, "holders": 0, "schemes": len(common)} for mo in all_months}
        for x in rows:
            if x.scheme_key in common and x.v_paise > 0:
                lk = like[_d(x.month).isoformat()]
                lk["shares"] += (x.q_e3 or 0) / 1000
                lk["value"] += x.v_paise / 100
                lk["holders"] += 1
        latest = all_months[-1].isoformat() if all_months else None
        schemes = sorted(by_scheme.values(), key=lambda s: -(s["cells"].get(latest, {}).get("v") or 0))
        for sch in schemes:
            sch["in_every_month"] = sch["scheme"] in common
        return {
            "instrument": {"id": inst.instrument_id, "name": inst.name, "isin": inst.isin, "industry": inst.industry,
                           "category": category(inst.asset_type, inst.name),
                           "cap_class": caps.get(inst.isin) if inst.isin else None, "cap_list_period": cap_period, **sec},
            "universe": universe, "months": [mo.isoformat() for mo in all_months], "latest": latest,
            "totals": totals, "like_for_like": like, "common_schemes": sorted(common), "schemes": schemes,
        }

    # ------------------------------------------------------------------ saved portfolios (user-owned)
    @r.get("/portfolios")
    def list_portfolios(db: DB = Depends(db_dep), user: int = Depends(current_user)):
        p = db.t.portfolio
        with db.engine.connect() as c:
            rows = c.execute(sa.select(p).where(p.c.user_id == user).order_by(p.c.name)).all()
        return [{"id": x.id, "name": x.name, "items": json.loads(x.input_json)} for x in rows]

    @r.post("/portfolios")
    def save_portfolio(body: dict, db: DB = Depends(db_dep), user: int = Depends(current_user)):
        name, items = (body.get("name") or "").strip(), body.get("items")
        if not name or not isinstance(items, list) or not items:
            raise HTTPException(400, "name and at least one item are required")
        clean = []
        for it in items:
            try:
                amt = Decimal(str(it["amount"]))
            except Exception:
                raise HTTPException(400, f"bad amount in {it}") from None
            if amt <= 0 or not it.get("scheme"):
                raise HTTPException(400, "every item needs a scheme and a positive amount")
            clean.append({"scheme": it["scheme"], "amount": str(amt)})
        p = db.t.portfolio
        with db.engine.begin() as c:
            existing = c.execute(sa.select(p.c.id).where(p.c.user_id == user, p.c.name == name)).scalar()
            vals = dict(input_json=json.dumps(clean), updated_at=sa.func.current_timestamp())
            if existing:
                c.execute(p.update().where(p.c.id == existing).values(**vals))
                return {"id": existing}
            return {"id": c.execute(p.insert().values(user_id=user, name=name, **vals)).inserted_primary_key[0]}

    @r.delete("/portfolios/{pid}")
    def delete_portfolio(pid: int, db: DB = Depends(db_dep), user: int = Depends(current_user)):
        p = db.t.portfolio
        with db.engine.begin() as c:
            n = c.execute(p.delete().where(p.c.id == pid, p.c.user_id == user)).rowcount
        if not n:
            raise HTTPException(404)
        return {"deleted": pid}

    # ------------------------------------------------------------------ look-through
    @r.post("/lookthrough")
    def lookthrough(body: dict, db: DB = Depends(db_dep)):
        items = body.get("items") or []
        months_n = max(1, min(int(body.get("months") or 6), 24))
        amounts: dict[str, Decimal] = {}
        for it in items:
            try:
                a = Decimal(str(it.get("amount")))
            except Exception:
                raise HTTPException(400, "amounts must be numbers") from None
            if a > 0 and it.get("scheme"):
                amounts[it["scheme"]] = amounts.get(it["scheme"], Decimal(0)) + a
        if not amounts:
            raise HTTPException(400, "add at least one scheme with an amount")
        total = sum(amounts.values())
        t = db.t
        m = t.mart_holding_change
        with db.engine.connect() as c:
            loaded = defaultdict(set)
            for x in c.execute(sa.select(t.scheme_month.c.scheme_key, t.scheme_month.c.month)):
                loaded[_d(x.month)].add(x.scheme_key)
            common = sorted(mo for mo, ks in loaded.items() if set(amounts) <= ks)[-months_n:]
            if not common:
                missing = {s: sorted(mo.isoformat() for mo, ks in loaded.items() if s in ks) for s in amounts}
                return {"months": [], "note": "no month in which every chosen scheme is loaded", "loaded_months": missing}
            rows = c.execute(sa.select(m.c.scheme_key, m.c.month, m.c.instrument_id, m.c.w_e6)
                             .where(m.c.scheme_key.in_(list(amounts)), m.c.month.in_(common))).all()
            insts = {x.instrument_id: x for x in c.execute(sa.select(t.instrument))}
            meta = {x.scheme_key: x for x in c.execute(
                sa.select(t.scheme.c.scheme_key, t.scheme.c.family, t.pension_fund.c.short_name, t.pension_fund.c.name)
                .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))}
            cap_period, caps = class_for_month(c, t, common[-1])
            book = SectorBook(c, t)
        w: dict[date, dict[str, dict[int, Decimal]]] = defaultdict(lambda: defaultdict(dict))
        for x in rows:
            if x.w_e6:
                w[_d(x.month)][x.scheme_key][x.instrument_id] = Decimal(x.w_e6) / 1_000_000
        by_month = {mo: exposures(amounts, w[mo]) for mo in common}
        latest = common[-1]
        ex = by_month[latest]

        def label(i):
            inst = insts.get(i)
            cat = category(inst.asset_type, inst.name) if inst else "Unclassified"
            sec = book.of(inst.isin).as_dict() if cat == "Equity" else {"sector": cat, "sector_basis": None}
            return {"instrument_id": i, "name": inst.name if inst else str(i), "isin": inst.isin if inst else None,
                    "industry": inst.industry if inst else None, "category": cat, **sec}

        holdings = []
        for i, e in sorted(ex.items(), key=lambda kv: -kv[1]["rupees"]):
            hist = []
            for mo in common:
                r_ = by_month[mo].get(i, {}).get("rupees", Decimal(0))
                hist.append({"month": mo.isoformat(), "rupees": _f(r_, 2), "pct": _f(r_ / total * 100, 4)})
            holdings.append({**label(i), "rupees": _f(e["rupees"], 2), "pct": _f(e["rupees"] / total * 100, 4),
                             "by_scheme": [{"scheme": s, "pf": (meta[s].short_name if s in meta else s), "rupees": _f(v, 2)}
                                           for s, v in sorted(e["by_scheme"].items(), key=lambda kv: -kv[1])],
                             "history": hist})
        mix = defaultdict(Decimal)
        for h in holdings:
            cat = h["category"]
            if not h["isin"] or cat == "Cash, TREPS & NCA":
                cat = "Cash & TREPS"  # same buckets as the analytics page
            elif cat == "Equity":
                cat = caps.get(h["isin"] or "", "Not in AMFI list")
            mix[cat] += Decimal(str(h["pct"]))
        sector_mix = defaultdict(Decimal)  # equity by Nifty sector; other lines by category (same buckets as the mix)
        for h in holdings:
            g = h["sector"] if h["category"] == "Equity" else ("Cash & TREPS" if not h["isin"] or h["category"] == "Cash, TREPS & NCA" else h["category"])
            sector_mix[g] += Decimal(str(h["pct"]))
        sec_pcts = [Decimal(str(h["pct"])) for h in holdings if h["isin"]]
        conc = concentration(sec_pcts)
        pairs = []
        keys = sorted(amounts)
        for a_i, a in enumerate(keys):
            for b in keys[a_i + 1:]:
                ha = [Holding(i, "", insts[i].isin, insts[i].asset_type, v) for i, v in w[latest][a].items() if i in insts]
                hb = [Holding(i, "", insts[i].isin, insts[i].asset_type, v) for i, v in w[latest][b].items() if i in insts]
                ov = overlap(ha, hb)
                pairs.append({"a": a, "b": b, "a_pf": meta[a].short_name if a in meta else a,
                              "b_pf": meta[b].short_name if b in meta else b, "overlap_w": _f(ov["overlap_w"], 2), "common": ov["common"]})
        return {
            "months": [mo.isoformat() for mo in common], "latest": latest.isoformat(), "total": _f(total, 2),
            "schemes": [{"scheme": s, "pf": (meta[s].short_name if s in meta else s), "family": meta[s].family if s in meta else "",
                         "amount": _f(a, 2), "share": _f(a / total * 100, 2)} for s, a in amounts.items()],
            "holdings": holdings, "mix": {k: _f(v, 4) for k, v in mix.items()},
            "sector_mix": {k: _f(v, 4) for k, v in sorted(sector_mix.items(), key=lambda kv: -kv[1])}, "cap_list_period": cap_period,
            "concentration": {"top10": _f(conc["top10"], 2), "hhi": _f(conc["hhi"], 1), "companies": conc["count"]},
            "overlaps": sorted(pairs, key=lambda p: -p["overlap_w"]),
        }

    return r
