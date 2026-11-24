"""Portfolio jobs: fetch recent monthly files for a PF, parse, gate (C8), store holdings. Idempotent.

A month that is already loaded is never overwritten: a different file for the same scheme and
month is quarantined as a possible restatement for the operator to review.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

import sqlalchemy as sa

from nps import raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.normalise import gates
from nps.normalise.instruments import map_positions
from nps.parsers import pf_portfolio
from nps.parsers.pf_sheet import LayoutUnknown, ParsedSheet

PFM = {"lic": "PFM003", "aditya_birla": "PFM010", "icici": "PFM007", "dsp": "PFM014", "axis": "PFM013",
       "kotak": "PFM005", "sbi": "PFM001", "uti": "PFM002", "hdfc": "PFM008", "tata": "PFM011"}


def _paise(d) -> int:
    return int((d * 100).to_integral_value())


def _e3(d) -> int | None:
    return None if d is None else int((d * 1000).to_integral_value())


def _w_e6(d) -> int | None:
    return None if d is None else int((d * 100 * 1_000_000).to_integral_value())


@dataclass
class LoadSummary:
    loaded: list[str] = field(default_factory=list)
    quarantined: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def load_file(db: DB, pf: str, stored: raw_store.Stored, family: str, summary: LoadSummary) -> None:
    t = db.t
    scheme_key = f"{PFM[pf]}:{family}"
    try:
        sheets = pf_portfolio.parse(pf, stored.content, only_family=family)
    except LayoutUnknown as e:
        reason = f"layout: {e}"
        raw_store.quarantine(db, f"pf_{pf}", stored.raw_file_id, reason)
        with db.engine.begin() as c:
            if not c.execute(sa.select(t.portfolio_file.c.id).where(
                    t.portfolio_file.c.raw_file_id == stored.raw_file_id, t.portfolio_file.c.sheet.is_(None))).first():
                c.execute(t.portfolio_file.insert().values(raw_file_id=stored.raw_file_id, pf=pf, scheme_key=scheme_key,
                                                           parser=pf_portfolio.PARSER_VERSION, status="quarantined", reason=reason))
        summary.quarantined.append(f"{stored.path.name[:12]}: {reason}")
        return
    load_parsed(db, pf, f"pf_{pf}", stored, scheme_key, family, sheets[family], pf_portfolio.PARSER_VERSION, summary)


def load_parsed(db: DB, pf: str, raw_source: str, stored: raw_store.Stored, scheme_key: str, family: str,
                ps: ParsedSheet, parser: str, summary: LoadSummary) -> None:
    """Gate (C8) and store one parsed sheet. Shared by pension funds and mutual funds."""
    t = db.t
    with db.engine.begin() as c:  # an earlier layout failure for this same file is now resolved
        c.execute(t.portfolio_file.update().where(t.portfolio_file.c.raw_file_id == stored.raw_file_id,
                                                  t.portfolio_file.c.sheet.is_(None)).values(status="superseded"))
        c.execute(t.quarantine.update().where(t.quarantine.c.raw_file_id == stored.raw_file_id,
                                              sa.or_(t.quarantine.c.reason.like("layout:%"),
                                                     t.quarantine.c.reason.like(f"layout ({family}):%")),  # MF: per fund
                                              t.quarantine.c.resolved_at.is_(None)).values(resolved_at=sa.func.current_timestamp()))
    month = ps.as_of.replace(day=1)
    label = f"{pf} {family} {month:%Y-%m}"
    with db.engine.begin() as c:
        prior = c.execute(sa.select(t.portfolio_file.c.id, t.portfolio_file.c.status).where(
            t.portfolio_file.c.raw_file_id == stored.raw_file_id, t.portfolio_file.c.sheet == ps.sheet)).first()
        if prior is not None and prior.status != "quarantined":
            summary.skipped.append(f"{label} (already processed)")
            return
        if prior is not None:
            # re-check a quarantined file (rules may have changed); its old reason stays in the quarantine log, resolved
            c.execute(t.quarantine.update().where(t.quarantine.c.raw_file_id == stored.raw_file_id,
                                                  t.quarantine.c.resolved_at.is_(None)).values(resolved_at=sa.func.current_timestamp()))
        inst = map_positions(c, t, pf, ps.positions)
        g = gates.check(ps, inst)
        existing = c.execute(sa.select(t.scheme_month).where(
            t.scheme_month.c.scheme_key == scheme_key, t.scheme_month.c.month == month)).first()
        failures = list(g.failures)
        if existing is not None:
            failures.append(f"{month:%Y-%m} is already loaded from file #{existing.portfolio_file_id}; "
                            "a different file for the same month is a possible restatement - review before replacing")
        status = "loaded" if not failures else "quarantined"
        checks = g.as_dict()
        checks["failures"] = failures
        vals = dict(
            raw_file_id=stored.raw_file_id, pf=pf, scheme_key=scheme_key, sheet=ps.sheet, month=month, as_of=ps.as_of,
            parser=parser, status=status, aum_paise=_paise(g.aum), rows=len(ps.positions),
            sum_weight_e6=_w_e6(g.sum_weight), sum_value_paise=_paise(g.sum_value),
            mapped_value_e6=int(g.mapped_share * 100 * 1_000_000), checks_json=json.dumps(checks),
            reason="; ".join(failures) or ("loaded with flag: " + "; ".join(g.flags) if g.flags else None))
        if prior is not None:
            c.execute(t.portfolio_file.update().where(t.portfolio_file.c.id == prior.id).values(**vals))
            pf_id = prior.id
        else:
            pf_id = c.execute(t.portfolio_file.insert().values(**vals)).inserted_primary_key[0]
        if status == "quarantined":
            summary.quarantined.append(f"{label}: {'; '.join(failures)}")
        else:
            c.execute(t.scheme_month.insert().values(scheme_key=scheme_key, month=month, as_of=ps.as_of,
                                                     aum_paise=_paise(g.aum), portfolio_file_id=pf_id))
            merged_into = {dup: first for first, dup in g.combine}
            recs: dict[int, dict] = {}
            for p in ps.positions:
                if p.row in merged_into:
                    r0 = recs[merged_into[p.row]]
                    r0["quantity_e3"] = None if r0["quantity_e3"] is None or p.quantity is None else r0["quantity_e3"] + _e3(p.quantity)
                    r0["market_value_paise"] += _paise(p.market_value)
                    r0["pct_aum_e6"] = None if r0["pct_aum_e6"] is None or p.weight is None else r0["pct_aum_e6"] + _w_e6(p.weight)
                    r0["raw_name"] = f"{r0['raw_name']} (rows {r0['source_row']}+{p.row})"[:300]
                    continue
                recs[p.row] = dict(
                    scheme_key=scheme_key, month=month, instrument_id=inst[p.row][0], leg="long",
                    quantity_e3=_e3(p.quantity), market_value_paise=_paise(p.market_value), pct_aum_e6=_w_e6(p.weight),
                    source_file_id=pf_id, source_row=p.row, raw_name=p.raw_name[:300],
                    section=(p.section or None) and p.section[:120])
            c.execute(t.holding.insert(), list(recs.values()))
            summary.loaded.append(label + (" (flagged)" if g.flags else ""))
    if status == "quarantined":
        raw_store.quarantine(db, raw_source, stored.raw_file_id, f"{label}: {'; '.join(failures)}"[:2000])


def fetch_recent(db: DB, client: PoliteClient, pf: str, family: str = "SCHEME E - TIER I", months: int = 7) -> LoadSummary:
    """Fetch and load the newest `months` monthly files for one PF and scheme family."""
    from nps.sources import pf_aditya_birla, pf_lic, pf_more

    summary = LoadSummary()
    discover = {"aditya_birla": lambda: pf_aditya_birla.discover(client)[:months],
                "icici": lambda: pf_more.discover_icici(client, months),
                "dsp": lambda: pf_more.discover_dsp(client, months),
                "axis": lambda: pf_more.discover_axis(client, months)}
    if pf in discover:
        refs = discover[pf]()
        for r in refs:  # fetch straight after discovery (ICICI links expire in 15 minutes)
            resp = client.get(r.url)
            resp.raise_for_status()
            load_file(db, pf, raw_store.store(db, f"pf_{pf}", resp), family, summary)
    elif pf == "lic":
        seen_months: set[date] = set()
        page = 1
        while len(seen_months) < months and page <= 30:
            rows = pf_lic.list_page(client, page)
            if not rows:
                break
            for title, url in rows:
                if not pf_lic.SCHEME_TITLES["E_TIER_I"].match(title):
                    continue
                resp = client.get(url)
                resp.raise_for_status()
                stored = raw_store.store(db, f"pf_{pf}", resp)
                load_file(db, pf, stored, family, summary)
                with db.engine.connect() as c:
                    m = c.execute(sa.select(db.t.portfolio_file.c.month).where(
                        db.t.portfolio_file.c.raw_file_id == stored.raw_file_id)).scalar()
                if m:
                    seen_months.add(m if isinstance(m, date) else date.fromisoformat(str(m)))
            page += 1
    else:
        raise ValueError(f"no adapter for {pf}")
    return summary
