"""Mutual-fund job: master rows, NAVs (checked against AMFI), monthly portfolios, for the universe in
sources/mf_universe.yaml (categories x AMCs, resolved against AMFI NAVAll.txt each run).

Funds share the pension-fund tables so the tracker, popups, rules, overlap and metrics work unchanged:
- pension_fund: one row per AMC, pfm_id like 'MFDSP'
- scheme: '<manager>:<name without brand>' (e.g. 'MFDSP:Flexi Cap Fund'), category = tag (Flexi, Small, ...)
- variant: 'MF<amfi code>' (Direct Plan - Growth), sector 'mutual-fund'; peer group per category for ranks
Universe is told apart by the 'MF' prefix. AMCs without an adapter are reported, never guessed.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa

from nps import raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.jobs.holdings import LoadSummary, load_parsed
from nps.parsers import mf_portfolio
from nps.parsers.pf_sheet import LayoutUnknown
from nps.sources import mf, mf_universe


NAV_GAP_DAYS = 4  # a long weekend; anything longer means missed runs


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x))


def peer_label(category: str, cfg: dict) -> str:
    c = cfg["categories"].get(category, {})
    return f"MF {c.get('label', category)} - Direct Growth"


def resolve(navall_text: str, cfg: dict | None = None) -> tuple[list[mf.SchemeRef], list[str]]:
    cfg = cfg or mf_universe.load_config()
    schemes, notes = mf_universe.resolve(navall_text, cfg)
    out, missing = [], defaultdict(int)
    for s in schemes:
        a = mf.BY_AMFI.get(s.amc.casefold())
        if a is None:
            missing[s.amc] += 1
            continue
        out.append(mf.SchemeRef(a, s.name, mf.family_of(s.name, s.amc), s.category, s.amfi_code))
    notes += [f"{amc}: {n} fund(s) chosen but no adapter yet (site needs recon)" for amc, n in sorted(missing.items())]
    keys = defaultdict(list)
    for r in out:
        keys[r.scheme_key].append(r.name)
    for k, names in keys.items():
        if len(names) > 1:
            notes.append(f"{k}: several funds map to one key {names}; only the first is followed")
    seen, uniq = set(), []
    for r in out:
        if r.scheme_key not in seen:
            seen.add(r.scheme_key)
            uniq.append(r)
    return uniq, notes


def ensure_master(db: DB, refs: list[mf.SchemeRef], names: dict[str, str], cfg: dict) -> None:
    t = db.t
    with db.engine.begin() as c:
        for r in refs:
            a = r.amc
            if not c.execute(sa.select(t.pension_fund.c.pfm_id).where(t.pension_fund.c.pfm_id == a.manager_id)).first():
                c.execute(t.pension_fund.insert().values(pfm_id=a.manager_id, name=a.amfi_name, short_name=a.short))
            vals = dict(pfm_id=a.manager_id, family=r.family, asset_class="E", tier=None, category=r.category, display_name=r.name)
            if c.execute(sa.select(t.scheme.c.scheme_key).where(t.scheme.c.scheme_key == r.scheme_key)).first():
                c.execute(t.scheme.update().where(t.scheme.c.scheme_key == r.scheme_key).values(category=r.category, display_name=r.name))
            else:
                c.execute(t.scheme.insert().values(scheme_key=r.scheme_key, **vals))
            code = f"MF{r.amfi_code}"
            v = dict(scheme_key=r.scheme_key, plan="DIRECT", short_label=peer_label(r.category, cfg), sector="mutual-fund",
                     published_name=names.get(r.amfi_code, f"{r.name} - Direct - Growth"), classified=True)
            if c.execute(sa.select(t.variant.c.code).where(t.variant.c.code == code)).first():
                c.execute(t.variant.update().where(t.variant.c.code == code).values(**v))
            else:
                c.execute(t.variant.insert().values(code=code, **v))
        # a renamed key (e.g. after tidying AMFI's 'UTI - Flexi Cap Fund.') leaves an empty scheme row behind: drop it
        used = sa.select(t.variant.c.scheme_key)
        has_data = sa.select(t.portfolio_file.c.scheme_key)
        c.execute(t.scheme.delete().where(t.scheme.c.scheme_key.like("MF%"), t.scheme.c.scheme_key.not_in(used),
                                          t.scheme.c.scheme_key.not_in(has_data)))


def load_navs(db: DB, client: PoliteClient, navall_text: str, navall_raw_id: int, refs: list[mf.SchemeRef]) -> dict:
    """Full history from mfapi.in once per fund (checked against AMFI); after that AMFI's own daily NAV.

    AMFI's file only has the latest day, so after days without a run the days in between would be lost. When the
    newest stored NAV is more than NAV_GAP_DAYS before AMFI's, the history is fetched again to fill the hole."""
    latest = mf.amfi_latest_navs(navall_text)
    t = db.t
    out = {"mf_nav_rows": 0, "errors": [], "warnings": []}
    with db.engine.connect() as c:
        newest = {code: _d(x) for code, x in c.execute(sa.select(t.nav_daily.c.code, sa.func.max(t.nav_daily.c.nav_date))
                                                       .where(t.nav_daily.c.code.like("MF%")).group_by(t.nav_daily.c.code))}
    for r in refs:
        code = f"MF{r.amfi_code}"
        amfi = latest.get(r.amfi_code)
        if not amfi:
            out["errors"].append(f"{r.name}: not in AMFI NAVAll - NAVs not loaded")
            continue
        rows: dict[date, Decimal] = {}
        raw_id = navall_raw_id
        if code not in newest or (amfi[0] - newest[code]).days > NAV_GAP_DAYS:
            resp = client.get(mf.MFAPI.format(code=r.amfi_code))
            if resp.status_code != 200:
                out["errors"].append(f"{r.name}: mfapi HTTP {resp.status_code}")
                continue
            stored = raw_store.store(db, "mfapi", resp)
            raw_id = stored.raw_file_id
            for d in resp.json().get("data", []):
                try:
                    rows[datetime.strptime(d["date"], "%d-%m-%Y").date()] = Decimal(d["nav"])
                except (KeyError, ValueError, ArithmeticError):
                    continue
            if amfi[0] in rows and rows[amfi[0]] != Decimal(amfi[1]):
                out["errors"].append(f"{r.name}: mfapi NAV {rows[amfi[0]]} on {amfi[0]} does not match AMFI {amfi[1]} - NAVs not loaded")
                continue
            if amfi[0] not in rows:
                out["warnings"].append(f"{r.name}: mfapi has no NAV for {amfi[0]} yet; AMFI's NAV used for that day")
        rows[amfi[0]] = Decimal(amfi[1])
        with db.engine.begin() as c:
            have = {x if isinstance(x, date) else date.fromisoformat(str(x)) for (x,) in
                    c.execute(sa.select(t.nav_daily.c.nav_date).where(t.nav_daily.c.code == code))}
            new = [dict(code=code, nav_date=d, nav_e6=int(v * 1_000_000), raw_file_id=raw_id) for d, v in rows.items() if d not in have]
            for i in range(0, len(new), 5000):
                c.execute(t.nav_daily.insert(), new[i:i + 5000])
        out["mf_nav_rows"] += len(new)
    return out


def run(db: DB, client: PoliteClient, months: int = 6, only: set[str] | None = None) -> dict:
    """only: limit to these adapter keys (e.g. {'mf_dsp'}) - for adding one AMC at a time."""
    navall = client.get(mf.NAVALL)
    navall.raise_for_status()
    nav_raw = raw_store.store(db, "amfi_nav", navall)
    cfg = mf_universe.load_config()
    refs, notes = resolve(navall.text, cfg)
    if only:
        refs = [r for r in refs if r.amc.key in only]
    ensure_master(db, refs, mf.amfi_scheme_names(navall.text, {r.amfi_code for r in refs}), cfg)
    out = load_navs(db, client, navall.text, nav_raw.raw_file_id, refs)
    from nps.normalise.instruments import reclassify

    out["instrument_rules"] = reclassify(db)
    out["mf_universe_notes"] = notes
    out["mf_funds_followed"] = len(refs)
    summary = LoadSummary()
    by_amc = defaultdict(list)
    for r in refs:
        by_amc[r.amc.key].append(r)
    for key, rs in by_amc.items():
        a = mf.BY_KEY[key]
        if a.mode == "inbox":  # no automated fetch: files arrive through the NPS Inbox
            out.setdefault("inbox_only", []).append(f"{a.short}: {len(rs)} fund(s) - save their monthly files into the inbox ({a.notes})")
            continue
        try:
            found = mf.discover(client, a, months, rs)
        except Exception as e:
            out["errors"].append(f"{a.short}: discovery failed: {type(e).__name__}: {e}")
            continue
        if not found:
            out["errors"].append(f"{a.short}: no monthly portfolio links found on {a.page}")
            continue
        fetched: dict[str, raw_store.Stored | None] = {}
        for r in rs:
            refs_r = found.get(r.name if a.mode == "per_scheme" else None, [])
            if not refs_r:
                out["errors"].append(f"{a.short} {r.family}: no file link found")
                continue
            by_month: dict = {}
            for f in refs_r:
                by_month.setdefault(f.month or f.url, []).append(f)
            for key_m, files in by_month.items():
                misses = []
                for f in files:  # equity / debt / FoF workbooks of the same month: the fund is in one of them
                    if f.url not in fetched:
                        resp = client.get(f.url)
                        if resp.status_code != 200:
                            out["errors"].append(f"{a.short}: HTTP {resp.status_code} for {f.url}")
                            fetched[f.url] = None
                            continue
                        fetched[f.url] = raw_store.store(db, a.key, resp)
                    stored = fetched[f.url]
                    if stored is None:
                        continue
                    try:
                        ps = mf_portfolio.parse(stored.content, r.pattern)
                    except LayoutUnknown as e:
                        misses.append((f, stored, e))
                        continue
                    load_parsed(db, a.key, a.key, stored, r.scheme_key, r.family, ps, mf_portfolio.PARSER_VERSION, summary)
                    break
                else:
                    if not misses:
                        continue
                    f, stored, e = next(((f, s_, e) for f, s_, e in misses if not str(e).startswith("0 workbooks")), misses[0])
                    if str(e).startswith("0 workbooks/sheets match") and f.month and launched_after(db, r, f.month):
                        out.setdefault("not_launched", []).append(f"{a.short} {r.family} {f.month:%Y-%m}: fund's first NAV is later")
                        continue
                    raw_store.quarantine(db, a.key, stored.raw_file_id, f"layout ({r.family}): {e}"[:500])
                    summary.quarantined.append(f"{a.short} {r.family} {f.month or f.title}: layout: {e}"[:300])
    out.update(mf_loaded=summary.loaded, quarantined=summary.quarantined, mf_skipped=len(summary.skipped))
    out["errors"] += stale_amcs(db, {r.amc.manager_id for r in refs if r.amc.mode != "inbox"})
    return out


def stale_amcs(db: DB, manager_ids: set[str]) -> list[str]:
    """An AMC whose newest loaded month trails the others by more than a month: its link pattern has probably
    changed (DSP renamed its zips in Aug 2026 and older files kept matching, so nothing failed loudly)."""
    t = db.t
    with db.engine.connect() as c:
        rows = c.execute(sa.select(t.scheme.c.pfm_id, sa.func.max(t.scheme_month.c.month).label("m"))
                         .join(t.scheme, t.scheme.c.scheme_key == t.scheme_month.c.scheme_key)
                         .where(t.scheme.c.pfm_id.in_(list(manager_ids))).group_by(t.scheme.c.pfm_id)).all()
    newest = {r.pfm_id: (r.m if isinstance(r.m, date) else date.fromisoformat(str(r.m))) for r in rows}
    if not newest:
        return []
    top = max(newest.values())
    idx = lambda d: d.year * 12 + d.month
    return [f"{pid}: newest portfolio is {m:%b %Y} while other fund houses have {top:%b %Y} - check the site's file names"
            for pid, m in sorted(newest.items()) if idx(top) - idx(m) > 1]


def launched_after(db: DB, r: mf.SchemeRef, month: date) -> bool:
    """True when the fund's first NAV is after that month ends: it was not launched, so its sheet cannot be there."""
    import calendar

    t = db.t
    with db.engine.connect() as c:
        first = c.execute(sa.select(sa.func.min(t.nav_daily.c.nav_date)).where(t.nav_daily.c.code == f"MF{r.amfi_code}")).scalar()
    if first is None:
        return False
    first = first if isinstance(first, date) else date.fromisoformat(str(first))
    return first > month.replace(day=calendar.monthrange(month.year, month.month)[1])


def known_schemes(db: DB) -> list[tuple[mf.Amc, str, str, "re.Pattern"]]:
    """Funds already set up in the DB: (adapter, scheme_key, family, name pattern). Used by the inbox."""
    t = db.t
    out = []
    with db.engine.connect() as c:
        for x in c.execute(sa.select(t.scheme.c.scheme_key, t.scheme.c.pfm_id, t.scheme.c.family, t.scheme.c.display_name)
                           .where(t.scheme.c.scheme_key.like("MF%"))):
            a = next((a for a in mf.ADAPTERS if a.manager_id == x.pfm_id), None)
            if a:
                out.append((a, x.scheme_key, x.family, mf.name_pattern(x.display_name or f"{a.short} {x.family}")))
    return out
