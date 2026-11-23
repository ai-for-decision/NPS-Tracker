"""Mutual-fund demo job: master rows, NAV history (checked against AMFI), monthly portfolios.

Funds are stored in the same tables as pension funds so the tracker, popups, rules, overlap and
metrics work unchanged:
- pension_fund: one row per AMC (the fund-manager table), pfm_id like 'MFNIPPON'
- scheme: '<manager>:Small Cap Fund'      variant: 'MF<amfi code>', plan DIRECT, sector 'mutual-fund'
Universe is told apart by the variant sector / the 'MF' prefix.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa

from nps import raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.jobs.holdings import LoadSummary, load_parsed
from nps.parsers import mf_portfolio
from nps.parsers.pf_sheet import LayoutUnknown
from nps.sources import mf

FAMILY = "Small Cap Fund"
LABEL = "MF Small Cap Fund - Direct Growth"  # peer group for ranks


def scheme_key(f: mf.Fund) -> str:
    return f"{f.manager_id}:{FAMILY}"


def ensure_master(db: DB, names: dict[str, str]) -> None:
    t = db.t
    with db.engine.begin() as c:
        for f in mf.FUNDS:
            if not c.execute(sa.select(t.pension_fund.c.pfm_id).where(t.pension_fund.c.pfm_id == f.manager_id)).first():
                c.execute(t.pension_fund.insert().values(pfm_id=f.manager_id, name=f.amc, short_name=f.short))
            if not c.execute(sa.select(t.scheme.c.scheme_key).where(t.scheme.c.scheme_key == scheme_key(f))).first():
                c.execute(t.scheme.insert().values(scheme_key=scheme_key(f), pfm_id=f.manager_id, family=FAMILY,
                                                   asset_class="E", tier=None))
            code = f"MF{f.amfi_code}"
            vals = dict(scheme_key=scheme_key(f), plan="DIRECT", short_label=LABEL, sector="mutual-fund",
                        published_name=names.get(f.amfi_code, f"{f.short} Small Cap Fund - Direct - Growth"), classified=True)
            if c.execute(sa.select(t.variant.c.code).where(t.variant.c.code == code)).first():
                c.execute(t.variant.update().where(t.variant.c.code == code).values(**vals))
            else:
                c.execute(t.variant.insert().values(code=code, **vals))


def load_navs(db: DB, client: PoliteClient, navall_text: str) -> dict:
    latest = mf.amfi_latest_navs(navall_text)
    t = db.t
    out = {"mf_nav_rows": 0, "errors": []}
    for f in mf.FUNDS:
        resp = client.get(mf.MFAPI.format(code=f.amfi_code))
        if resp.status_code != 200:
            out["errors"].append(f"{f.short}: mfapi HTTP {resp.status_code}")
            continue
        stored = raw_store.store(db, "mfapi", resp)
        data = resp.json().get("data", [])
        rows = {}
        for d in data:
            try:
                rows[datetime.strptime(d["date"], "%d-%m-%Y").date()] = Decimal(d["nav"])
            except (KeyError, ValueError, ArithmeticError):
                continue
        amfi = latest.get(f.amfi_code)
        if not amfi:
            out["errors"].append(f"{f.short}: not in AMFI NAVAll - NAVs not loaded")
            continue
        if amfi[0] in rows:
            if rows[amfi[0]] != Decimal(amfi[1]):
                out["errors"].append(f"{f.short}: mfapi NAV {rows[amfi[0]]} on {amfi[0]} does not match AMFI {amfi[1]} - NAVs not loaded")
                continue
        else:  # mirror lags AMFI: keep its history, add AMFI's own latest NAV, and say the check could not run
            out.setdefault("warnings", []).append(f"{f.short}: mfapi has no NAV for {amfi[0]} yet; AMFI's NAV used for that day, "
                                                  "history not cross-checked this run")
            rows[amfi[0]] = Decimal(amfi[1])
        code = f"MF{f.amfi_code}"
        with db.engine.begin() as c:
            have = {r[0] if isinstance(r[0], date) else date.fromisoformat(str(r[0])) for r in
                    c.execute(sa.select(t.nav_daily.c.nav_date).where(t.nav_daily.c.code == code))}
            new = [dict(code=code, nav_date=d, nav_e6=int(v * 1_000_000), raw_file_id=stored.raw_file_id)
                   for d, v in rows.items() if d not in have]
            for i in range(0, len(new), 5000):
                c.execute(t.nav_daily.insert(), new[i:i + 5000])
        out["mf_nav_rows"] += len(new)
    return out


def run(db: DB, client: PoliteClient, months: int = 6) -> dict:
    navall = client.get(mf.NAVALL)
    navall.raise_for_status()
    raw_store.store(db, "amfi_nav", navall)
    ensure_master(db, mf.amfi_scheme_names(navall.text, {f.amfi_code for f in mf.FUNDS}))
    out = load_navs(db, client, navall.text)
    summary = LoadSummary()
    for f in mf.FUNDS:
        try:
            refs = mf.discover(client, f, months)
        except Exception as e:
            out["errors"].append(f"{f.short}: discovery failed: {type(e).__name__}: {e}")
            continue
        if not refs:
            out["errors"].append(f"{f.short}: no monthly portfolio links found on {f.page}")
        for r in refs:
            resp = client.get(r.url)
            if resp.status_code != 200:
                out["errors"].append(f"{f.short}: HTTP {resp.status_code} for {r.url}")
                continue
            stored = raw_store.store(db, f.key, resp)
            try:
                ps = mf_portfolio.parse(stored.content, f.scheme)
            except LayoutUnknown as e:
                raw_store.quarantine(db, f.key, stored.raw_file_id, f"layout: {e}")
                summary.quarantined.append(f"{f.short} {r.month or r.title}: layout: {e}")
                continue
            load_parsed(db, f.key, f.key, stored, scheme_key(f), FAMILY, ps, mf_portfolio.PARSER_VERSION, summary)
    out.update(mf_loaded=summary.loaded, quarantined=summary.quarantined, mf_skipped=len(summary.skipped))
    return out
