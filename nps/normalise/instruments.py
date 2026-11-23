"""Instrument master and alias mapping. Rules are explicit; anything else stays unmapped for review.

ISIN rules (Indian ISIN: IN + issuer type + 4-char issuer + 2-char security type + serial + check):
- INE......01.. -> equity share
- INE......25.. -> REIT / InvIT unit (checked against the name: REIT, InvIT or Trust)
- INE......04.. -> preference share (checked against the name: PREFERENCE)
Anything else is stored as an 'unclassified' instrument (kept, shown, and counted as unmapped).
- INF...        -> mutual fund / ETF unit
Non-ISIN lines are mapped only by label: TREPS, net current assets / cash, aggregated money-market MF.
"""

from __future__ import annotations

import re

import sqlalchemy as sa

from nps.parsers.pf_sheet import Position

SYNTHETIC = {
    "treps": ("treps_repo", "TREPS (tri-party repo)"),
    "nca": ("cash_nca", "Cash & net current assets"),
    "cash": ("cash_nca", "Cash"),
    "mf_aggregate": ("mf_unit", "Money-market mutual fund units (not itemised)"),
}


def asset_type_for_isin(isin: str, name: str) -> str | None:
    if isin.startswith("INF"):
        return "mf_unit"
    if isin.startswith("INE") and len(isin) == 12:
        sec = isin[7:9]
        if sec == "01":
            return "equity"
        if sec == "25" and re.search(r"\b(REIT|INVIT|TRUST)\b", name, re.I):
            return "reit_invit"
        if sec == "04" and re.search(r"PREFERENCE", name, re.I):
            return "preference"
    return None


def map_positions(conn, t, pf: str, positions: list[Position]) -> dict[int, tuple[int, bool]]:
    """{position.row: (instrument_id, mapped)}. Creates instruments and aliases as needed.
    mapped is False for 'unclassified' instruments (kept, but not counted as mapped)."""
    out: dict[int, int | None] = {}
    for p in positions:
        raw_isin = p.raw_isin if p.kind == "isin" else ""
        alias = conn.execute(sa.select(t.instrument_alias).where(
            t.instrument_alias.c.source == pf, t.instrument_alias.c.raw_name == p.raw_name[:300],
            t.instrument_alias.c.raw_isin == raw_isin)).first()
        if alias is not None:
            out[p.row] = (alias.instrument_id, alias.confidence != "unmapped")
            continue
        inst_id, confidence = None, "unmapped"
        if p.kind == "isin":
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
        conn.execute(t.instrument_alias.insert().values(
            source=pf, raw_name=p.raw_name[:300], raw_isin=raw_isin, instrument_id=inst_id, confidence=confidence))
        out[p.row] = (inst_id, confidence != "unmapped")
    return out
