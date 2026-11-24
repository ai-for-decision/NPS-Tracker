"""Instrument master and alias mapping. Rules are explicit; anything else stays unmapped for review.

ISIN rules (Indian ISIN: IN + issuer type + 4-char issuer + 2-char security type + serial + check):
- INE......01.. -> equity share
- INE......25.. / 23.. -> REIT / InvIT unit (checked against the name: REIT, InvIT or Trust)
- INE......04.. -> preference share (checked against the name: PREFERENCE)
- INF...        -> mutual fund / ETF unit
- IN0..IN8     -> Government security: G-sec, state development loan, T-bill (RBI-issued ISINs)
- IN9......01.. -> partly paid-up equity share
- INE......07.. / 08.. -> bond / debenture; 14.. -> commercial paper; 15.. -> securitised debt; 16.. or D... -> certificate of deposit  => 'debt'
- a valid non-Indian ISIN -> 'foreign_equity' (or 'foreign_fund' when the name says ETF / fund)  [MF multi-asset funds]
Anything else is stored as an 'unclassified' instrument (kept, shown, and counted as unmapped).
Non-ISIN lines are mapped only by label: TREPS, net current assets / cash, aggregated money-market MF, and
futures / options (a row in a DERIVATIVES section, or named '... Future(s)' / with an expiry date), kept as their
own 'derivative' instrument per contract name - a separate leg, never merged into the stock.
"""

from __future__ import annotations

import re
from dataclasses import replace

import sqlalchemy as sa

from nps.parsers.pf_sheet import Position

SYNTHETIC = {
    "treps": ("treps_repo", "TREPS (tri-party repo)"),
    "nca": ("cash_nca", "Cash & net current assets"),
    "cash": ("cash_nca", "Cash"),
    "mf_aggregate": ("mf_unit", "Money-market mutual fund units (not itemised)"),
}


DERIVATIVE_SECTION = re.compile(r"derivative|futures?\b|options?\b|hedg|\bswaps?\b", re.I)
DERIVATIVE_NAME = re.compile(r"\bfut(ure)?s?\b|\betcd\b|\boption\b|\b(call|put)\b|\d{1,2}[-/ ](\d{1,2}|[A-Za-z]{3})[-/ ]\d{2,4}\s*$|\b\d{2}[A-Z]{3}\d{2,4}\b", re.I)
DERIVATIVE_TAG = re.compile(r"futures?\b|options?\b|\bswaps?\b", re.I)  # the Rating/Industry cell, e.g. 'Commodity Futures'
FUND_NAME = re.compile(r"\betf\b|\bfund\b|ishares|\bucits\b", re.I)


def asset_type_for_isin(isin: str, name: str) -> str | None:
    if len(isin) != 12:
        return None
    if isin.startswith("INF"):
        return "mf_unit"
    if isin.startswith("IN9") and isin[7:9] == "01":
        return "equity"  # IN9: partly paid-up shares (e.g. Bharti Airtel PP)
    if isin.startswith("IN") and isin[2].isdigit() and isin[2] != "9":
        return "govt_security"
    if isin.startswith("INE"):
        sec = isin[7:9]
        if sec == "01":
            return "equity"
        if sec in ("25", "23") and re.search(r"\b(REIT|INVIT|TRUST)\b", name, re.I):
            return "reit_invit"
        if sec == "04" and re.search(r"PREFERENCE", name, re.I):
            return "preference"
        if sec in ("07", "08", "14", "15", "16") or sec.startswith("D"):  # 15: securitised debt (PTC)
            return "debt"
        return None
    if not isin.startswith("IN") and re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", isin):
        return "foreign_fund" if FUND_NAME.search(name) else "foreign_equity"
    return None


COMMODITY_SECTION = re.compile(r"commodit", re.I)
COMMODITY_NAME = re.compile(r"^\s*(gold|silver)\b", re.I)


def is_commodity(p: Position) -> bool:
    """Physical-delivery gold / silver held directly (e.g. DSP's 'Commodities: GOLD, SILVER'), not a derivative."""
    return p.kind != "isin" and not is_derivative(p) and bool(
        p.section and COMMODITY_SECTION.search(p.section) and COMMODITY_NAME.search(p.raw_name or ""))


def is_derivative(p: Position) -> bool:
    """A futures / options line: no ISIN, and either in a derivatives section or named like a contract."""
    if p.kind == "isin":
        # quant lists stock futures under '(a) Index / Stock Futures' with the underlying's ISIN: still a derivative leg
        return bool(p.section and re.search(r"\bfutures?\b|\boptions?\b|derivative", p.section, re.I)
                    and not re.search(r"equity|listed", p.section, re.I))
    tag = f"{p.industry or ''} {p.rating or ''}"
    return bool((p.section and DERIVATIVE_SECTION.search(p.section)) or DERIVATIVE_NAME.search(p.raw_name or "")
                or DERIVATIVE_TAG.search(tag))


def map_positions(conn, t, pf: str, positions: list[Position]) -> dict[int, tuple[int, bool]]:
    """{position.row: (instrument_id, mapped)}. Creates instruments and aliases as needed.
    mapped is False for 'unclassified' instruments (kept, but not counted as mapped)."""
    out: dict[int, int | None] = {}
    for p in positions:
        raw_isin = p.raw_isin if p.kind == "isin" else ""
        deriv_with_isin = p.kind == "isin" and is_derivative(p)  # same name + ISIN as the stock: never share its alias
        alias = None if deriv_with_isin else conn.execute(sa.select(t.instrument_alias).where(
            t.instrument_alias.c.source == pf, t.instrument_alias.c.raw_name == p.raw_name[:300],
            t.instrument_alias.c.raw_isin == raw_isin)).first()
        if alias is not None:
            out[p.row] = (alias.instrument_id, alias.confidence != "unmapped")
            continue
        inst_id, confidence = None, "unmapped"
        if p.kind == "isin" and not asset_type_for_isin(p.raw_isin, p.raw_name) and re.search(r"\bTREPS\b|\bCBLO\b|tri[- ]?party", p.raw_name, re.I):
            p = replace(p, kind="treps")  # e.g. quant's 'INCBLO011026' passes the check digit but is a TREPS deal code
        if p.kind == "other" and re.search(r"\bTREPS?\b|tri[- ]?party|reverse repo", p.section or "", re.I) \
                and re.fullmatch(r"(TRP|TREPS?|CBLO)[\s_-]*\d{4,8}", p.raw_name.strip(), re.I):
            p = replace(p, kind="treps")  # PPFAS names its TREPS deal by code ('TRP_021126') under 'Reverse Repo / TREPS'
        if is_derivative(p) and p.kind == "isin":
            side = "short" if p.market_value < 0 else "long"
            name = f"{re.sub(r'\s+', ' ', p.raw_name).strip()[:170]} futures/options ({side})"
            row = conn.execute(sa.select(t.instrument.c.instrument_id).where(
                t.instrument.c.isin.is_(None), t.instrument.c.asset_type == "derivative", t.instrument.c.name == name)).first()
            inst_id = row.instrument_id if row else conn.execute(
                t.instrument.insert().values(asset_type="derivative", name=name, industry=p.industry or None)).inserted_primary_key[0]
            confidence = "rule"
        elif p.kind == "isin":
            row = conn.execute(sa.select(t.instrument.c.instrument_id).where(t.instrument.c.isin == p.raw_isin)).first()
            if row:
                inst_id, confidence = row.instrument_id, "isin"
            else:
                at = asset_type_for_isin(p.raw_isin, p.raw_name)
                if at:
                    inst_id = conn.execute(t.instrument.insert().values(
                        asset_type=at, name=p.raw_name[:200], isin=p.raw_isin, industry=(p.industry or None))
                    ).inserted_primary_key[0]
                    confidence = "isin"
        elif is_derivative(p):
            side = "short" if p.market_value < 0 else "long"  # legs stay separate: a hedge never nets into its asset
            name = f"{re.sub(r'\s+', ' ', p.raw_name).strip()[:185]} ({side})"
            row = conn.execute(sa.select(t.instrument.c.instrument_id).where(
                t.instrument.c.isin.is_(None), t.instrument.c.asset_type == "derivative", t.instrument.c.name == name)).first()
            inst_id = row.instrument_id if row else conn.execute(
                t.instrument.insert().values(asset_type="derivative", name=name)).inserted_primary_key[0]
            confidence = "rule"
        elif is_commodity(p):
            name = f"{COMMODITY_NAME.search(p.raw_name).group(1).title()} (physical / commodity holding)"
            row = conn.execute(sa.select(t.instrument.c.instrument_id).where(
                t.instrument.c.isin.is_(None), t.instrument.c.asset_type == "commodity", t.instrument.c.name == name)).first()
            inst_id = row.instrument_id if row else conn.execute(
                t.instrument.insert().values(asset_type="commodity", name=name)).inserted_primary_key[0]
            confidence = "rule"
        elif p.kind in SYNTHETIC:
            at, name = SYNTHETIC[p.kind]
            row = conn.execute(sa.select(t.instrument.c.instrument_id).where(
                t.instrument.c.isin.is_(None), t.instrument.c.name == name)).first()
            inst_id = row.instrument_id if row else conn.execute(
                t.instrument.insert().values(asset_type=at, name=name)).inserted_primary_key[0]
            confidence = "rule"
        if inst_id is None:
            # keep the row: an 'unclassified' instrument, flagged for review and counted as unmapped
            isin = p.raw_isin if p.kind == "isin" else None
            existing = conn.execute(sa.select(t.instrument.c.instrument_id).where(t.instrument.c.isin == isin)).first() if isin else None
            inst_id = existing.instrument_id if existing else conn.execute(t.instrument.insert().values(
                asset_type="unclassified", name=p.raw_name[:200], isin=isin, industry=p.industry or None)).inserted_primary_key[0]
        if not deriv_with_isin:
            conn.execute(t.instrument_alias.insert().values(
                source=pf, raw_name=p.raw_name[:300], raw_isin=raw_isin, instrument_id=inst_id, confidence=confidence))
        out[p.row] = (inst_id, confidence != "unmapped")
    return out


def reclassify(db) -> dict:
    """Re-apply the ISIN rules to instruments stored as 'unclassified' before a rule existed, and forget cached
    'unmapped' aliases without an ISIN so derivative / cash rules can see them again. Idempotent."""
    t = db.t
    changed = {}
    with db.engine.begin() as c:
        for x in c.execute(sa.select(t.instrument.c.instrument_id, t.instrument.c.isin, t.instrument.c.name)
                           .where(t.instrument.c.asset_type == "unclassified", t.instrument.c.isin.is_not(None))).all():
            at = asset_type_for_isin(x.isin, x.name or "")
            if at:
                c.execute(t.instrument.update().where(t.instrument.c.instrument_id == x.instrument_id).values(asset_type=at))
                c.execute(t.instrument_alias.update().where(t.instrument_alias.c.instrument_id == x.instrument_id,
                                                            t.instrument_alias.c.confidence == "unmapped").values(confidence="isin"))
                changed[at] = changed.get(at, 0) + 1
        n = c.execute(t.instrument_alias.delete().where(t.instrument_alias.c.confidence == "unmapped")).rowcount
        # label rules for derivatives / commodities are cheap to re-run and may have been refined: never trust the cache
        ids = sa.select(t.instrument.c.instrument_id).where(t.instrument.c.asset_type.in_(["derivative", "commodity"]))
        n += c.execute(t.instrument_alias.delete().where(t.instrument_alias.c.confidence == "rule",
                                                         t.instrument_alias.c.raw_isin == "",
                                                         t.instrument_alias.c.instrument_id.in_(ids))).rowcount
    return {"reclassified": changed, "unmapped_aliases_cleared": n}
