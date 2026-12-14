"""Holdings API: tracker (F2/F3), popup (F4), biggest moves. Reads only the local DB.

All numbers come from mart_holding_change / holding (computed in nps.compute.holding_change).
The browser only formats them.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException

from nps import config
from nps.compute.holding_change import prev_month
from nps.compute.sectors import SECTOR_ORDER, SectorBook
from nps.db import DB

GROUP_ORDER = ["Equity", "Foreign equity & funds", "Derivatives", "REIT / InvIT", "Equity ETFs & funds", "Gold & silver ETFs",
               "Gold & silver (commodity)", "Government securities", "Corporate debt & money market", "Liquid & overnight funds", "Cash, TREPS & NCA", "Unclassified"]
_GOLD = re.compile(r"\b(gold|silver)\b", re.I)
_LIQUID = re.compile(r"liquid|overnight|money[- ]market|treasury|not itemised", re.I)


def category(asset_type: str, name: str) -> str:
    """Display category of an instrument. Fixed rules on asset type and name (see DECISIONS.md)."""
    if asset_type in ("equity", "preference"):
        return "Equity"
    if asset_type == "reit_invit":
        return "REIT / InvIT"
    if asset_type == "mf_unit":
        if _GOLD.search(name or ""):
            return "Gold & silver ETFs"
        if _LIQUID.search(name or ""):
            return "Liquid & overnight funds"
        return "Equity ETFs & funds"
    if asset_type in ("treps_repo", "cash_nca"):
        return "Cash, TREPS & NCA"
    if asset_type == "govt_security":
        return "Government securities"
    if asset_type == "debt":
        return "Corporate debt & money market"
    if asset_type in ("foreign_equity", "foreign_fund"):
        return "Foreign equity & funds"
    if asset_type == "derivative":
        return "Derivatives"
    if asset_type == "commodity":
        return "Gold & silver (commodity)"
    return "Unclassified"


def _d(x) -> date | None:
    return None if x is None else (x if isinstance(x, date) else date.fromisoformat(str(x)))


def _rs(paise) -> float | None:
    return None if paise is None else paise / 100


def _pct(e6) -> float | None:
    return None if e6 is None else e6 / 1_000_000


def router(db_dep) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/holdings/schemes")
    def schemes(db: DB = Depends(db_dep)):
        t = db.t
        with db.engine.connect() as c:
            sms = c.execute(sa.select(t.scheme_month.c.scheme_key, t.scheme_month.c.month, t.scheme_month.c.as_of,
                                      t.scheme_month.c.aum_paise).order_by(t.scheme_month.c.month)).all()
            q = c.execute(sa.select(t.portfolio_file.c.scheme_key, t.portfolio_file.c.month, t.portfolio_file.c.reason)
                          .where(t.portfolio_file.c.status == "quarantined")).all()
            fl = c.execute(sa.select(t.portfolio_file.c.scheme_key, t.portfolio_file.c.month, t.portfolio_file.c.reason)
                           .where(t.portfolio_file.c.status == "loaded", t.portfolio_file.c.reason.like("loaded with flag%"))).all()
            meta = {row.scheme_key: row for row in c.execute(
                sa.select(t.scheme.c.scheme_key, t.scheme.c.family, t.scheme.c.category, t.scheme.c.display_name,
                          t.pension_fund.c.short_name, t.pension_fund.c.name)
                .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))}
        out = defaultdict(lambda: {"months": [], "quarantined": [], "flagged": []})
        for s in sms:
            out[s.scheme_key]["months"].append({"month": _d(s.month), "as_of": _d(s.as_of), "aum": _rs(s.aum_paise)})
        for x in q:
            out[x.scheme_key]["quarantined"].append({"month": _d(x.month), "reason": x.reason})
        for x in fl:
            out[x.scheme_key]["flagged"].append({"month": _d(x.month), "reason": x.reason.removeprefix("loaded with flag: ")})
        res = []
        for sk, v in out.items():
            m = meta.get(sk)
            res.append({"scheme_key": sk, "pf": (m.short_name or m.name) if m else sk, "family": m.family if m else "",
                        "universe": "mf" if sk.startswith("MF") else "nps",
                        "category": (m.category if m and m.category else ("NPS " + m.family.title().replace("Scheme ", "") if m else "")),
                        "display_name": (m.display_name if m and m.display_name else None), **v})
        return sorted(res, key=lambda x: (x["pf"], x["family"]))

    @r.get("/mf/pending")
    def mf_pending(db: DB = Depends(db_dep)):
        """Fund houses we may not fetch (robots.txt, tokens, encryption): their funds, why, and where to download."""
        from nps.sources import mf

        t = db.t
        with db.engine.connect() as c:
            loaded = {x for (x,) in c.execute(sa.select(t.scheme_month.c.scheme_key).distinct())}
            funds = c.execute(sa.select(t.scheme.c.scheme_key, t.scheme.c.pfm_id, t.scheme.c.category, t.scheme.c.display_name)
                              .where(t.scheme.c.scheme_key.like("MF%"))).all()
        out = []
        for a in mf.ADAPTERS:
            if a.mode != "inbox":
                continue
            fs = [{"scheme": f.scheme_key, "name": f.display_name, "category": f.category, "loaded": f.scheme_key in loaded}
                  for f in funds if f.pfm_id == a.manager_id]
            n = a.notes.lower()
            why = ("the site's robots.txt asks automated tools not to download these files" if "robots" in n
                   else "the site's file list needs a login token or encrypted requests" if ("token" in n or "key" in n or "encrypt" in n)
                   else a.notes)
            out.append({"amc": a.short, "page": a.page, "why": why, "detail": a.notes, "funds": sorted(fs, key=lambda x: x["name"] or ""),
                        "waiting": sum(1 for f in fs if not f["loaded"])})
        return {"inbox": str(config.INBOX_DIR), "houses": out}

    @r.get("/tracker")
    def tracker(scheme: str, months: int = 4, month: date | None = None, db: DB = Depends(db_dep)):
        t = db.t
        m = t.mart_holding_change
        months = max(1, min(months, 24))
        with db.engine.connect() as c:
            loaded = [(_d(x.month), _d(x.as_of), x.aum_paise) for x in c.execute(
                sa.select(t.scheme_month).where(t.scheme_month.c.scheme_key == scheme).order_by(t.scheme_month.c.month))]
            if not loaded:
                raise HTTPException(404, "no loaded months for this scheme")
            upto = month or loaded[-1][0]
            window = [x for x in loaded if x[0] <= upto][-months:]
            if not window:
                raise HTTPException(404, "no loaded month on or before that date")
            ms = [x[0] for x in window]
            rows = c.execute(sa.select(m, t.instrument.c.name, t.instrument.c.isin, t.instrument.c.asset_type,
                                       t.instrument.c.industry)
                             .join(t.instrument, t.instrument.c.instrument_id == m.c.instrument_id)
                             .where(m.c.scheme_key == scheme, m.c.month.in_(ms))).all()
            spark_rows = c.execute(sa.select(m.c.instrument_id, m.c.month, m.c.w_e6).where(m.c.scheme_key == scheme)
                                   .order_by(m.c.month)).all()
            book = SectorBook(c, t)
            basis = {}
            for x in c.execute(sa.select(t.scheme_month.c.month, t.portfolio_file.c.checks_json)
                               .join(t.portfolio_file, t.portfolio_file.c.id == t.scheme_month.c.portfolio_file_id)
                               .where(t.scheme_month.c.scheme_key == scheme, t.scheme_month.c.month.in_(ms))):
                try:
                    basis[_d(x.month)] = json.loads(x.checks_json or "{}").get("derivative_basis", "all")
                except ValueError:
                    basis[_d(x.month)] = "all"
            fam = c.execute(sa.select(t.scheme.c.family, t.pension_fund.c.short_name).join(
                t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id).where(t.scheme.c.scheme_key == scheme)).first()
        latest = ms[-1]
        spark = defaultdict(list)
        for x in spark_rows:
            if _d(x.month) <= latest:
                spark[x.instrument_id].append({"month": _d(x.month).isoformat(), "w": _pct(x.w_e6)})
        by_inst: dict[int, dict] = {}
        for x in rows:
            mo = _d(x.month)
            if x.instrument_id not in by_inst:
                g = category(x.asset_type, x.name)
                # equity is split by Nifty sector; every other line keeps its category as its "sector" group
                sec = book.of(x.isin).as_dict() if g == "Equity" else {"sector": g, "sector_basis": None, "sector_index": None,
                                                                       "sector_index_as_of": None, "sebi_industry": None}
                by_inst[x.instrument_id] = {
                    "instrument_id": x.instrument_id, "name": x.name, "isin": x.isin, "asset_type": x.asset_type,
                    "group": g, "industry": x.industry, "cells": {}, "change": None,
                    "spark": spark.get(x.instrument_id, [])[-12:], **sec}
            it = by_inst[x.instrument_id]
            it["cells"][mo.isoformat()] = {"w": _pct(x.w_e6), "q": None if x.q_e3 is None else x.q_e3 / 1000,
                                           "v": _rs(x.v_paise), "status": x.status}
            if mo == latest:
                it["change"] = {
                    "status": x.status, "negligible_base": bool(x.negligible_base), "estimated": bool(x.estimated),
                    "prev_month": _d(x.prev_month), "q": None if x.q_e3 is None else x.q_e3 / 1000,
                    "q_prev": None if x.q_prev_e3 is None else x.q_prev_e3 / 1000,
                    "dq": None if x.dq_e3 is None else x.dq_e3 / 1000, "dq_pct": None if x.dq_pct_e4 is None else x.dq_pct_e4 / 10_000,
                    "v": _rs(x.v_paise), "v_prev": _rs(x.v_prev_paise),
                    "dv": None if x.v_prev_paise is None else _rs(x.v_paise - x.v_prev_paise),
                    "flow": _rs(x.flow_paise), "price_effect": _rs(x.price_effect_paise),
                    "w": _pct(x.w_e6), "w_prev": _pct(x.w_prev_e6), "passive_w": _pct(x.passive_w_e6),
                    "active_dw": _pct(x.active_dw_e6), "months_held": x.months_held, "rank": x.rank_in_scheme,
                    "holders": x.holders, "holders_of": x.holders_of, "notes": x.notes}
        # ties broken by instrument id: the order never depends on the database's row order, so a shorter
        # window is an exact slice of a longer one (the hosted site relies on this, see nps/site.py)
        items = sorted(by_inst.values(), key=lambda i: (GROUP_ORDER.index(i["group"]) if i["group"] in GROUP_ORDER else 9,
                                                        -abs((i["change"] or {}).get("flow") or 0), i["instrument_id"]))
        def subtotals(key: str, order: list[str]) -> dict:
            out = {}
            for g in order:
                per = {}
                for mo in ms:
                    k = mo.isoformat()
                    cells = [i["cells"][k] for i in items if i[key] == g and k in i["cells"]]
                    ws = [x["w"] for x in cells if x["w"] is not None]
                    vs = [x["v"] for x in cells if x["v"] is not None]
                    if ws:
                        per[k] = {"w": round(sum(ws), 6), "v": round(sum(vs), 2)}
                if per:
                    out[g] = per
            return out

        sector_order = SECTOR_ORDER + [g for g in GROUP_ORDER if g != "Equity"]
        totals = subtotals("group", GROUP_ORDER)
        sector_totals = subtotals("sector", sector_order)
        # the fund's own basis (C8): derivative legs its GRAND TOTAL leaves out are left out of the reconciliation too
        def counted(i: dict, k: str, mo: date) -> bool:
            b = basis.get(mo, "all")
            if i["group"] != "Derivatives" or b == "all":
                return True
            return b == "short_excluded" and (i["cells"][k]["v"] or 0) >= 0

        grand = {}
        for (mo, as_of, aum) in window:
            k = mo.isoformat()
            ws = [i["cells"][k]["w"] for i in items if k in i["cells"] and i["cells"][k]["w"] is not None and counted(i, k, mo)]
            grand[k] = {"w": round(sum(ws), 6), "aum": _rs(aum), "as_of": as_of, "derivative_basis": basis.get(mo, "all")}
        # per-month fund summary: AUM, change vs previous loaded month, NAV return, money traded
        aum_by = {mo: aum for (mo, _a, aum) in loaded}
        stats = {}
        for (mo, as_of, aum) in window:
            mrows = [x for x in rows if _d(x.month) == mo]
            r_p = next((x.r_p_e6 for x in mrows if x.r_p_e6 is not None), None)
            prev = prev_month(mo)
            flows = [x.flow_paise for x in mrows if x.flow_paise is not None]
            stats[mo.isoformat()] = {
                "aum": _rs(aum), "as_of": as_of,
                "aum_prev": _rs(aum_by.get(prev)),
                "aum_change_pct": None if prev not in aum_by else round((aum - aum_by[prev]) / aum_by[prev] * 100, 4),
                "nav_return_pct": _pct(r_p),
                "buys": _rs(sum(f for f in flows if f > 0)) if flows else None,
                "sells": _rs(sum(f for f in flows if f < 0)) if flows else None,
            }
        return {"scheme": scheme, "pf": fam.short_name if fam else None, "family": fam.family if fam else None,
                "months": [x.isoformat() for x in ms], "as_of": {x[0].isoformat(): x[1] for x in window},
                "latest": latest, "rows": items, "group_totals": totals, "grand": grand, "month_stats": stats,
                "group_order": GROUP_ORDER, "sector_totals": sector_totals, "sector_order": sector_order,
                "sector_index_as_of": {k: v.isoformat() for k, v in book.index_as_of.items()}}

    @r.get("/popup")
    def popup(scheme: str, month: date, instrument: int, db: DB = Depends(db_dep)):
        with db.engine.connect() as c:
            out = popup_data(c, db.t, scheme, month, instrument)
        if out is None:
            raise HTTPException(404)
        return out

    @r.get("/moves")
    def moves(month: date | None = None, limit: int = 200, universe: str = "nps", schemes: str = "",
              direction: str = "all", statuses: str = "", min_flow_cr: float = 0.0, db: DB = Depends(db_dep)):
        """Biggest |flow ₹| across the chosen schemes for one month in which all of them are loaded (C7).

        schemes: comma-separated scheme keys (default: every scheme in the universe)
        direction: all | buys | sells;  statuses: comma-separated (NEW,ADD,...);  min_flow_cr: minimum |flow| in ₹ crore
        """
        with db.engine.connect() as c:
            return moves_data(c, db.t, month, max(1, min(limit, 1000)), universe, schemes, direction, statuses, min_flow_cr)

    return r



def popup_data(c, t, scheme: str, month: date, instrument: int) -> dict | None:
    """The hover popup for one holding (F4). One definition, used by /api/popup and by the hosted-site export."""
    m = t.mart_holding_change
    x = c.execute(sa.select(m).where(m.c.scheme_key == scheme, m.c.month == month,
                                     m.c.instrument_id == instrument)).first()
    if x is None:
        return None
    inst = c.execute(sa.select(t.instrument).where(t.instrument.c.instrument_id == instrument)).one()
    disclosed = c.execute(sa.select(t.holding.c.pct_aum_e6).where(
        t.holding.c.scheme_key == scheme, t.holding.c.month == month, t.holding.c.instrument_id == instrument)).scalar()
    hist = c.execute(sa.select(m.c.month, m.c.q_e3, m.c.w_e6).where(
        m.c.scheme_key == scheme, m.c.instrument_id == instrument, m.c.month <= month).order_by(m.c.month)).all()

    def src(file_id, row):
        if not file_id:
            return None
        f = c.execute(sa.select(t.portfolio_file.c.sheet, t.portfolio_file.c.pf, t.portfolio_file.c.as_of,
                                t.raw_file.c.path, t.raw_file.c.first_url)
                      .join(t.raw_file, t.raw_file.c.id == t.portfolio_file.c.raw_file_id)
                      .where(t.portfolio_file.c.id == file_id)).one()
        return {"pf": f.pf, "sheet": f.sheet, "row": row, "as_of": _d(f.as_of),
                "local_file": str(config.RAW_DIR / f.path), "url": f.first_url}

    return {
        "instrument": {"id": inst.instrument_id, "name": inst.name, "isin": inst.isin, "asset_type": inst.asset_type,
                       "industry": inst.industry},
        "month": month, "prev_month": _d(x.prev_month), "status": x.status, "negligible_base": bool(x.negligible_base),
        "estimated": bool(x.estimated), "notes": x.notes,
        "price": None if x.price_e4 is None else x.price_e4 / 10_000,
        "price_prev": None if x.price_prev_e4 is None else x.price_prev_e4 / 10_000, "price_source": x.price_source,
        "q": None if x.q_e3 is None else x.q_e3 / 1000, "q_prev": None if x.q_prev_e3 is None else x.q_prev_e3 / 1000,
        "dq": None if x.dq_e3 is None else x.dq_e3 / 1000, "dq_pct": None if x.dq_pct_e4 is None else x.dq_pct_e4 / 10_000,
        "v": _rs(x.v_paise), "v_prev": _rs(x.v_prev_paise),
        "w": _pct(x.w_e6), "w_prev": _pct(x.w_prev_e6), "passive_w": _pct(x.passive_w_e6),
        "w_disclosed": _pct(disclosed),
        "w_disclosed_differs": disclosed is not None and x.w_e6 is not None and abs(disclosed - x.w_e6) > 10_000,
        "active_dw": _pct(x.active_dw_e6), "drift_dw": None if x.passive_w_e6 is None or x.w_prev_e6 is None else _pct(x.passive_w_e6 - x.w_prev_e6),
        "flow": _rs(x.flow_paise), "price_effect": _rs(x.price_effect_paise),
        "r_i": _pct(x.r_i_e6), "r_p": _pct(x.r_p_e6), "rank": x.rank_in_scheme, "holders": x.holders,
        "holders_of": x.holders_of, "months_held": x.months_held,
        "history": [{"month": _d(h.month), "q": None if h.q_e3 is None else h.q_e3 / 1000, "w": _pct(h.w_e6)} for h in hist][-12:],
        "source": src(x.source_file_id, x.source_row), "prev_source": src(x.prev_source_file_id, x.prev_source_row),
    }


def moves_data(c, t, month: date | None, limit: int | None, universe: str, schemes: str, direction: str,
               statuses: str, min_flow_cr: float) -> dict:
    """Biggest |flow ₹| moves (F3/M4 view). One definition, used by /api/moves and the hosted-site export.
    limit=None returns every row (the hosted site then applies the same filters in the browser)."""
    from nps.api.analytics import in_universe

    m = t.mart_holding_change
    sms = [x for x in c.execute(sa.select(t.scheme_month.c.scheme_key, t.scheme_month.c.month)).all()
           if in_universe(x.scheme_key, universe)]
    names = {x.scheme_key: x for x in c.execute(
        sa.select(t.scheme.c.scheme_key, t.scheme.c.family, t.pension_fund.c.short_name, t.pension_fund.c.name)
        .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))}
    available = sorted({x.scheme_key for x in sms})
    chosen = [k for k in schemes.split(",") if k in available] or available
    by_month = defaultdict(set)
    for x in sms:
        by_month[_d(x.month)].add(x.scheme_key)
    complete = sorted(mo for mo, ks in by_month.items() if set(chosen) <= ks)
    months_any = sorted(mo for mo, ks in by_month.items() if set(chosen) & ks)
    if month is None:
        if complete:
            month = complete[-1]
        elif months_any:  # no month has every chosen fund: the month that has the most, latest first;
            month = max(months_any, key=lambda mo: (len(set(chosen) & by_month[mo]), mo))  # the rest are named
        else:
            return {"month": None, "complete_months": [], "months": [], "schemes": [], "rows": [],
                    "note": "no month in which any chosen scheme is loaded"}
    q = (sa.select(m, t.instrument.c.name, t.instrument.c.isin, t.instrument.c.industry)
         .join(t.instrument, t.instrument.c.instrument_id == m.c.instrument_id)
         .where(m.c.month == month, m.c.flow_paise.is_not(None), m.c.flow_paise != 0, m.c.scheme_key.in_(chosen)))
    if direction == "buys":
        q = q.where(m.c.flow_paise > 0)
    elif direction == "sells":
        q = q.where(m.c.flow_paise < 0)
    st = [x for x in statuses.split(",") if x]
    if st:
        q = q.where(m.c.status.in_(st))
    if min_flow_cr > 0:
        q = q.where(sa.func.abs(m.c.flow_paise) >= int(min_flow_cr * 1e9))
    # ties broken by scheme then instrument, so the order never depends on the database's row order
    q = q.order_by(sa.func.abs(m.c.flow_paise).desc(), m.c.scheme_key, m.c.instrument_id)
    rows = c.execute(q if limit is None else q.limit(limit)).all()
    missing = sorted(set(chosen) - by_month.get(month, set()))
    label = lambda k: {"scheme": k, "pf": (names[k].short_name or names[k].name) if k in names else k,
                       "family": names[k].family if k in names else ""}
    return {"month": month, "complete_months": complete, "months": months_any, "schemes": [label(k) for k in available],
            "chosen": chosen, "missing_schemes": missing,
            "note": None if not missing else f"{len(missing)} chosen scheme(s) not loaded for this month (left out, never mixed with another month)",
            "rows": [{**label(x.scheme_key), "instrument_id": x.instrument_id, "name": x.name, "isin": x.isin,
                      "industry": x.industry, "status": x.status, "negligible_base": bool(x.negligible_base),
                      "flow": _rs(x.flow_paise), "price_effect": _rs(x.price_effect_paise), "v": _rs(x.v_paise),
                      "w": _pct(x.w_e6), "w_prev": _pct(x.w_prev_e6), "active_dw": _pct(x.active_dw_e6),
                      "dq_pct": None if x.dq_pct_e4 is None else x.dq_pct_e4 / 10_000, "estimated": bool(x.estimated),
                      "holders": x.holders, "holders_of": x.holders_of}
                     for x in rows]}
