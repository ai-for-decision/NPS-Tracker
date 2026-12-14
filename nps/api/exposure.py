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
from fastapi import APIRouter, Depends, HTTPException, Request

from nps import assets
from nps.api import refdata
from nps.api.analytics import in_universe
from nps.api.auth import current_user, optional_user
from nps.api.cache import memo
from nps.api.holdings import category
from nps.compute.lookthrough import concentration, exposures
from nps.compute.overlap import Holding, overlap
from nps.compute.sectors import SectorBook
from nps.db import DB, UserDB
from nps.sources.amfi_mcap import class_for_month
from nps.users import store

SECURITY = ("equity", "preference", "reit_invit", "mf_unit", "unclassified", "foreign_equity", "foreign_fund")


def _d(x):
    return x if isinstance(x, date) or x is None else date.fromisoformat(str(x))


def _f(x, dp=4):
    return None if x is None else float(round(Decimal(x), dp))


def _search_index(db: DB, version: str, universe: str) -> list[dict]:
    """Every security any fund in the universe holds, with its latest-month holders and value. Built once per data
    version (one pass over the holdings), then each search is a scan of ~2,000 small rows in memory."""
    def build():
        t = db.t
        m = t.mart_holding_change
        with db.engine.connect() as c:
            rows = c.execute(
                sa.select(t.instrument.c.instrument_id, t.instrument.c.name, t.instrument.c.isin, t.instrument.c.industry,
                          t.instrument.c.asset_type, m.c.scheme_key, m.c.month, m.c.v_paise)
                .join(m, m.c.instrument_id == t.instrument.c.instrument_id)
                .where(t.instrument.c.asset_type.in_(SECURITY), t.instrument.c.isin.is_not(None), m.c.v_paise > 0)).all()
        agg: dict[int, dict] = {}
        for x in rows:
            if not in_universe(x.scheme_key, universe):
                continue
            a = agg.setdefault(x.instrument_id, {"instrument_id": x.instrument_id, "name": x.name, "isin": x.isin,
                                                 "industry": x.industry, "category": category(x.asset_type, x.name),
                                                 "schemes": set(), "value": 0, "last_month": None,
                                                 "hay": f"{x.name} {x.isin} {x.industry or ''}".lower()})
            mo = _d(x.month)
            if a["last_month"] is None or mo > a["last_month"]:
                a["last_month"], a["schemes"], a["value"] = mo, set(), 0
            if mo == a["last_month"]:
                a["schemes"].add(x.scheme_key)
                a["value"] += x.v_paise
        out = [{**{k: v for k, v in a.items() if k not in ("schemes", "value", "hay")}, "holders": len(a["schemes"]),
                "value": a["value"] / 100, "_hay": a["hay"]} for a in agg.values()]
        return sorted(out, key=lambda a: -a["value"])
    return memo("company_search", version, build, db.url, universe)


def router(db_dep) -> APIRouter:
    r = APIRouter(prefix="/api")

    # ------------------------------------------------------------------ company search
    @r.get("/company/search")
    def search(request: Request, q: str = "", universe: str = "nps", limit: int = 20, db: DB = Depends(db_dep)):
        words = [w for w in q.lower().split() if w][:8]
        index = _search_index(db, request.app.state.version(), universe if universe in ("nps", "mf", "all") else "nps")
        out = []
        for a in index:  # already sorted by value, biggest holding first
            if all(w in a["_hay"] for w in words):
                out.append({k: v for k, v in a.items() if k != "_hay"})
                if len(out) >= max(1, min(limit, 100)):
                    break
        return out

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

    # ------------------------------------------------------------------ saved portfolios (user-owned, users database)
    def udb(request: Request) -> UserDB:
        return request.app.state.user_db()

    @r.get("/portfolios")
    def list_portfolios(u: UserDB = Depends(udb), user: int | None = Depends(optional_user)):
        if user is None:
            return []
        return [{"id": x["id"], "name": x["name"], "items": [assets.normalise_item(i) for i in x["data"]]}
                for x in store.list_portfolios(u, user)]

    @r.post("/portfolios")
    def save_portfolio(body: dict, u: UserDB = Depends(udb), user: int = Depends(current_user)):
        name = (body.get("name") or "").strip()[:100]
        try:
            items = assets.normalise_items(body.get("items"))
        except assets.ItemError as e:
            raise HTTPException(400, str(e)) from None
        if not name:
            raise HTTPException(400, "name and at least one item are required")
        return {"id": store.save_portfolio(u, user, name, items)}

    @r.delete("/portfolios/{pid}")
    def delete_portfolio(pid: int, u: UserDB = Depends(udb), user: int = Depends(current_user)):
        if not store.delete_portfolio(u, user, pid):
            raise HTTPException(404)
        return {"deleted": pid}

    # ------------------------------------------------------------------ look-through (X-ray)
    @r.post("/lookthrough")
    def lookthrough(request: Request, body: dict, db: DB = Depends(db_dep)):
        """X-ray of any mix of asset classes. Funds are looked through their disclosed holdings in ONE month for all
        of them (never mixed): the month that covers the most of your money, latest on a tie. Anything that can't be
        looked through (not loaded, a different month, an asset class without data yet) is listed with the reason,
        never estimated."""
        try:
            items = assets.normalise_items(body.get("items"))
        except assets.ItemError as e:
            raise HTTPException(400, str(e)) from None
        months_n = max(1, min(int(body.get("months") or 6), 24))
        version = request.app.state.version()
        insts = refdata.instruments(db, version)
        meta = refdata.scheme_meta(db, version)
        loaded = refdata.loaded_months(db, version)
        funds: dict[str, Decimal] = {}
        direct: dict[int, Decimal] = {}
        left_out: list[dict] = []
        entered = Decimal(0)
        for it in items:
            a, k, amt = it["asset"], it["key"], Decimal(it["amount"])
            entered += amt
            cls = assets.REGISTRY[a]
            if cls.how == assets.FUND:
                funds[k] = funds.get(k, Decimal(0)) + amt
            elif cls.how == assets.DIRECT and k.isdigit() and int(k) in insts:
                direct[int(k)] = direct.get(int(k), Decimal(0)) + amt
            elif cls.how == assets.DIRECT:
                left_out.append({"asset": a, "key": k, "label": k, "amount": _f(amt, 2), "reason": "Unknown share: pick it from the company search."})
            else:
                left_out.append({"asset": a, "key": k, "label": k, "amount": _f(amt, 2), "reason": cls.note})
        latest_of = {f: max((mo for mo, ks in loaded.items() if f in ks), default=None) for f in funds}
        for f in [f for f, mo in latest_of.items() if mo is None]:
            why = "Not a scheme we know." if f not in meta else "This fund's holdings haven't been loaded yet."
            left_out.append({"asset": assets.asset_of_scheme(f), "key": f, "label": _label(meta, f), "amount": _f(funds.pop(f), 2), "reason": why})
        best = None
        if funds:  # the month covering the most money, latest on a tie
            best = max(loaded, key=lambda mo: (sum((v for f, v in funds.items() if f in loaded[mo]), Decimal(0)), mo))
            for f in [f for f in funds if f not in loaded[best]]:
                left_out.append({"asset": assets.asset_of_scheme(f), "key": f, "label": _label(meta, f), "amount": _f(funds.pop(f), 2),
                                 "reason": f"Its holdings are for {latest_of[f]:%b %Y}; the rest of your funds are for {best:%b %Y}, "
                                           "and months are never mixed."})
        if not funds and not direct:
            return {"months": [], "note": "nothing here can be looked through yet", "not_included": left_out,
                    "entered_total": _f(entered, 2),
                    "loaded_months": {f: sorted(mo.isoformat() for mo, ks in loaded.items() if f in ks) for f in latest_of}}
        if best is None:  # shares only: show the latest month any fund is loaded, for the dates
            best = max(loaded) if loaded else date.today().replace(day=1)
        common = sorted(mo for mo, ks in loaded.items() if mo <= best and set(funds) <= ks)[-months_n:] or [best]
        amounts = {**funds, **{f"stock:{i}": v for i, v in direct.items()}}
        total = sum(amounts.values())
        t = db.t
        m = t.mart_holding_change
        with db.engine.connect() as c:
            rows = c.execute(sa.select(m.c.scheme_key, m.c.month, m.c.instrument_id, m.c.w_e6)
                             .where(m.c.scheme_key.in_(list(funds)), m.c.month.in_(common))).all() if funds else []
        cap_period, caps = refdata.cap_classes(db, version, common[-1])
        book = refdata.sector_book(db, version)
        w: dict[date, dict[str, dict[int, Decimal]]] = defaultdict(lambda: defaultdict(dict))
        for x in rows:
            if x.w_e6:
                w[_d(x.month)][x.scheme_key][x.instrument_id] = Decimal(x.w_e6) / 1_000_000
        for mo in common:  # a share you hold yourself is 100% that share, every month
            for i in direct:
                w[mo][f"stock:{i}"][i] = Decimal(100)
        by_month = {mo: exposures(amounts, w[mo]) for mo in common}
        latest = common[-1]
        ex = by_month[latest]

        holdings = []
        # ties broken by id/key throughout, so the order never depends on row order (the hosted site's browser copy
        # of this function, web/lib/hosted/xray.ts, must give the identical answer)
        for i, e in sorted(ex.items(), key=lambda kv: (-kv[1]["rupees"], kv[0])):
            hist = []
            for mo in common:
                r_ = by_month[mo].get(i, {}).get("rupees", Decimal(0))
                hist.append({"month": mo.isoformat(), "rupees": _f(r_, 2), "pct": _f(r_ / total * 100, 4)})
            holdings.append({**xray_label(insts.get(i), i, book), "rupees": _f(e["rupees"], 2), "pct": _f(e["rupees"] / total * 100, 4),
                             "by_scheme": [{"scheme": s, "pf": _pf(meta, insts, s), "rupees": _f(v, 2)}
                                           for s, v in sorted(e["by_scheme"].items(), key=lambda kv: (-kv[1], kv[0]))],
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
        keys = sorted(funds)
        for a_i, a in enumerate(keys):
            for b in keys[a_i + 1:]:
                ha = [Holding(i, "", insts[i].isin, insts[i].asset_type, v) for i, v in w[latest][a].items() if i in insts]
                hb = [Holding(i, "", insts[i].isin, insts[i].asset_type, v) for i, v in w[latest][b].items() if i in insts]
                ov = overlap(ha, hb)
                pairs.append({"a": a, "b": b, "a_pf": meta[a].short_name if a in meta else a,
                              "b_pf": meta[b].short_name if b in meta else b, "overlap_w": _f(ov["overlap_w"], 2), "common": ov["common"]})
        return {
            "months": [mo.isoformat() for mo in common], "latest": latest.isoformat(), "total": _f(total, 2),
            "entered_total": _f(entered, 2), "covered_pct": _f(total / entered * 100, 2) if entered else None,
            "not_included": left_out,
            "schemes": [{"scheme": s, "pf": _pf(meta, insts, s), "family": _family(meta, insts, s),
                         "asset": "stock" if s.startswith("stock:") else assets.asset_of_scheme(s),
                         "amount": _f(a, 2), "share": _f(a / total * 100, 2),
                         "latest_loaded": None if s.startswith("stock:") else latest_of[s].isoformat()} for s, a in amounts.items()],
            "holdings": holdings, "mix": {k: _f(v, 4) for k, v in mix.items()},
            "sector_mix": {k: _f(v, 4) for k, v in sorted(sector_mix.items(), key=lambda kv: (-kv[1], kv[0]))}, "cap_list_period": cap_period,
            "concentration": {"top10": _f(conc["top10"], 2), "hhi": _f(conc["hhi"], 1), "companies": conc["count"]},
            "overlaps": sorted(pairs, key=lambda p: (-p["overlap_w"], p["a"], p["b"])),
        }

    return r


def xray_label(inst, i: int, book) -> dict:
    """How the X-ray names and groups one line (instrument). Shared with the hosted-site export."""
    cat = category(inst.asset_type, inst.name) if inst else "Unclassified"
    sec = book.of(inst.isin).as_dict() if cat == "Equity" else {"sector": cat, "sector_basis": None}
    return {"instrument_id": i, "name": inst.name if inst else str(i), "isin": inst.isin if inst else None,
            "industry": inst.industry if inst else None, "category": cat, **sec}


def _label(meta, key: str) -> str:
    x = meta.get(key)
    return f"{x.short_name or x.name} · {x.family}" if x else key


def _pf(meta, insts, key: str) -> str:
    if key.startswith("stock:"):
        return "Held directly"
    return (meta[key].short_name or meta[key].name) if key in meta else key


def _family(meta, insts, key: str) -> str:
    if key.startswith("stock:"):
        i = insts.get(int(key[6:]))
        return i.name if i else key
    return meta[key].family if key in meta else ""
