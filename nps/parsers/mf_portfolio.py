"""Mutual-fund monthly portfolio parser (SEBI format; one sheet per scheme, often many schemes per file).

The sheet is chosen by the scheme's name in its title rows. Differences from the PF layout are
handled from the file itself, never assumed:
- value unit from the value column header: "Rs. in Lacs/Lakhs" x 1,00,000; "Crore" x 1,00,00,000; else rupees
- weights: fractions if the GRAND TOTAL weight is ~1, percentages (divided by 100) if ~100
"""

from __future__ import annotations

import io
import re
from decimal import ROUND_HALF_UP, Decimal

from python_calamine import CalamineWorkbook

from nps.parsers.pf_sheet import LayoutUnknown, ParsedSheet, read

PARSER_VERSION = "mf_portfolio/1"
AS_OF = re.compile(r"portfolio (statement|as on)", re.I)
NEVER = re.compile(r"^\b$")  # MF sheets carry no 'Name of the Pension Fund' label


def unit_scale(header: str) -> Decimal:
    h = header.lower()
    if re.search(r"lacs?|lakhs?", h):
        return Decimal(100_000)
    if re.search(r"crores?|\bcr\b", h):
        return Decimal(10_000_000)
    return Decimal(1)


def find_sheet(wb, scheme_pattern: re.Pattern) -> str:
    hits = []
    for n in wb.sheet_names:
        rows = wb.get_sheet_by_name(n).to_python()[:10]
        texts = [str(x).strip() for r in rows for x in r if x not in ("", None)]
        if any(scheme_pattern.search(t) for t in texts):
            hits.append(n)
    if len(hits) != 1:
        raise LayoutUnknown(f"{len(hits)} sheets match {scheme_pattern.pattern!r}: {hits[:5]}")
    return hits[0]


def parse(content: bytes, scheme_pattern: re.Pattern) -> ParsedSheet:
    try:
        wb = CalamineWorkbook.from_filelike(io.BytesIO(content))
    except Exception as e:
        raise LayoutUnknown(f"not a readable workbook: {type(e).__name__}: {e}") from None
    name = find_sheet(wb, scheme_pattern)
    ps = read(name, wb.get_sheet_by_name(name).to_python(), AS_OF, NEVER, NEVER)
    scale = unit_scale(ps.value_header)
    gw = ps.grand_total.weight
    if gw is None:
        raise LayoutUnknown(f"{name}: GRAND TOTAL has no weight; cannot tell fraction from percent")
    if abs(gw - 1) < Decimal("0.05"):
        wdiv = Decimal(1)
    elif abs(gw - 100) < Decimal("5"):
        wdiv = Decimal(100)
    else:
        raise LayoutUnknown(f"{name}: GRAND TOTAL weight {gw} is neither ~1 nor ~100")
    q = Decimal("0.01")
    for p in ps.positions:
        p.market_value = (p.market_value * scale).quantize(q, rounding=ROUND_HALF_UP)
        p.weight = None if p.weight is None else p.weight / wdiv
    ps.grand_total.market_value = (ps.grand_total.market_value * scale).quantize(q, rounding=ROUND_HALF_UP)
    ps.grand_total.weight = gw / wdiv
    for t in ps.subtotals:
        t.market_value = None if t.market_value is None else (t.market_value * scale).quantize(q, rounding=ROUND_HALF_UP)
        t.weight = None if t.weight is None else t.weight / wdiv
    ps.scheme_label = name
    ps.notes.append(f"values x {scale} from header {ps.value_header!r}; weights / {wdiv}")
    return ps
