"""Parser for NPS Trust NAV downloads (tab-separated text served with an .xls name).

Two known layouts, chosen by exact header fingerprint:
  daily:   ID, DATE OF NAV, PFM NAME, SCHEME ID, SCHEME NAME, NAV VALUE
  history: ID, DATE OF NAV, PFM ID, PFM NAME, SCHEME ID, SCHEME NAME, NAV VALUE
Anything else raises LayoutUnknown (the caller quarantines the file). No guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

PARSER_VERSION = "npst_nav/1"

LAYOUTS = {
    ("ID", "DATE OF NAV", "PFM NAME", "SCHEME ID", "SCHEME NAME", "NAV VALUE"): "daily",
    ("ID", "DATE OF NAV", "PFM ID", "PFM NAME", "SCHEME ID", "SCHEME NAME", "NAV VALUE"): "history",
}
SCHEME_RE = re.compile(r"^SM(\d{3})\d{3}$")
NAV_RE = re.compile(r"^\d{1,7}(\.\d{1,6})?$")


class LayoutUnknown(ValueError):
    pass


class BadRow(ValueError):
    pass


@dataclass(frozen=True)
class NavRow:
    line_no: int
    nav_date: date
    pfm_id: str
    pfm_name: str
    code: str
    scheme_name: str
    nav: Decimal

    @property
    def nav_e6(self) -> int:
        return int(self.nav * 1_000_000)


def parse(content: bytes) -> tuple[str, list[NavRow]]:
    text = content.decode("utf-8-sig")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise LayoutUnknown("empty file")
    header = tuple(h.strip() for h in lines[0].split("\t"))
    layout = LAYOUTS.get(header)
    if layout is None:
        raise LayoutUnknown(f"unknown header: {header!r}")
    rows: list[NavRow] = []
    for i, ln in enumerate(lines[1:], start=2):
        f = [x.strip() for x in ln.split("\t")]
        if len(f) != len(header):
            raise BadRow(f"line {i}: expected {len(header)} fields, got {len(f)}")
        rec = dict(zip(header, f))
        code = rec["SCHEME ID"]
        m = SCHEME_RE.match(code)
        if not m:
            raise BadRow(f"line {i}: bad scheme id {code!r}")
        pfm_from_code = f"PFM{m.group(1)}"
        pfm_id = rec.get("PFM ID", pfm_from_code)
        if pfm_id != pfm_from_code:
            raise BadRow(f"line {i}: PFM ID {pfm_id} does not match scheme {code}")
        try:
            d = date.fromisoformat(rec["DATE OF NAV"])
        except ValueError:
            raise BadRow(f"line {i}: bad date {rec['DATE OF NAV']!r}") from None
        raw_nav = rec["NAV VALUE"]
        if not NAV_RE.match(raw_nav):
            raise BadRow(f"line {i}: bad NAV {raw_nav!r}")
        try:
            nav = Decimal(raw_nav)
        except InvalidOperation:
            raise BadRow(f"line {i}: bad NAV {raw_nav!r}") from None
        if nav <= 0:
            raise BadRow(f"line {i}: non-positive NAV {raw_nav!r}")
        rows.append(NavRow(i, d, pfm_id, rec["PFM NAME"], code, rec["SCHEME NAME"], nav))
    return layout, rows
