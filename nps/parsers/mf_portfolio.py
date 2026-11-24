"""Mutual-fund monthly portfolio parser (SEBI format; one sheet per scheme, often many schemes per file).

The sheet is chosen by the scheme's name in its title rows. Differences from the PF layout are
handled from the file itself, never assumed:
- value unit from the value column header: "Rs. in Lacs/Lakhs" x 1,00,000; "Crore" x 1,00,00,000; else rupees
- weights: fractions if the GRAND TOTAL weight is ~1, percentages (divided by 100) if ~100
"""

from __future__ import annotations

import io
import re
import zipfile
from decimal import ROUND_HALF_UP, Decimal

from python_calamine import CalamineWorkbook

from nps.parsers.pf_sheet import LayoutUnknown, ParsedSheet, read

PARSER_VERSION = "mf_portfolio/1"
AS_OF = re.compile(r"portfolio (statement|as on)|disclosure as (of|on)", re.I)
NEVER = re.compile(r"^\b$")  # MF sheets carry no 'Name of the Pension Fund' label


def unit_scale(header: str) -> Decimal:
    h = header.lower()
    if re.search(r"lacs?|lakhs?", h):
        return Decimal(100_000)
    if re.search(r"crores?|\bcr\b", h):
        return Decimal(10_000_000)
    return Decimal(1)


BLOCK_START = re.compile(r"^\s*SCHEME\s*CODE\s*\w*?STARTS\s*$", re.I)
BLOCK_TITLE = re.compile(r"^\s*SCHEME\s*:\s*(.+?)\s*$", re.I)


def sheets(wb) -> list[tuple[str, list[list]]]:
    """(name, rows) per sheet; a sheet holding many schemes as stacked blocks (UTI: 'SCHEME CODE042STARTS' ...
    'SCHEME: UTI - Flexi Cap Fund.' ... 'TOTAL : UTI - Flexi Cap Fund.') is split into one entry per block, and the
    block's closing 'TOTAL : <scheme>' row is read as its GRAND TOTAL (that is what it is: the scheme's net assets)."""
    out = []
    for n in wb.sheet_names:
        rows = wb.get_sheet_by_name(n).to_python()
        starts = [i for i, r in enumerate(rows) if r and BLOCK_START.match(str(r[0]))]
        if len(starts) < 2:
            out.append((n, rows))
            continue
        for k, s0 in enumerate(starts):
            block = [list(r) for r in rows[s0:(starts[k + 1] if k + 1 < len(starts) else len(rows))]]
            title = next((m.group(1) for r in block[:6] for c in r[:1] if (m := BLOCK_TITLE.match(str(c)))), None)
            if title:
                closing = re.compile(rf"^\s*TOTAL\s*:\s*{re.escape(title)}\s*$", re.I)
                for r in reversed(block):
                    j = next((j for j, c in enumerate(r) if c not in ("", None) and closing.match(str(c))), None)
                    if j is not None:
                        r[j] = "GRAND TOTAL"
                        break
            out.append((f"{n}#{title or k}", block))
    return out


def find_sheet(wb, scheme_pattern: re.Pattern) -> tuple[str, list[list]]:
    """The one sheet (or block) whose title rows name the scheme and that holds a portfolio table."""
    hits = []
    for n, rows in sheets(wb):
        head = rows[:20]
        texts = [str(x).strip() for r in head[:10] for x in r if x not in ("", None)]
        if not any(scheme_pattern.search(t) for t in texts):
            continue
        if not any(re.match(r"^isin", str(x).strip(), re.I) for r in head for x in r if x not in ("", None)):
            continue  # names the scheme but has no ISIN column: a contents / index page
        hits.append((n, rows))
    if len(hits) != 1:
        raise LayoutUnknown(f"{len(hits)} sheets match {scheme_pattern.pattern!r}: {[h[0] for h in hits][:5]}")
    return hits[0]


def workbooks(content: bytes) -> list[tuple[str, bytes]]:
    """[(member name, bytes)]: the file itself, or each workbook inside a zip (DSP publishes one zip per month)."""
    if content[:2] != b"PK" or not zipfile.is_zipfile(io.BytesIO(content)):
        return [("", content)]
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        try:  # an xlsx is itself a zip: only treat it as an archive if it holds workbooks
            names = [i.filename for i in z.infolist() if re.search(r"\.(xlsx?|xlsm)$", i.filename, re.I) and not i.is_dir()]
        except zipfile.BadZipFile:
            return [("", content)]
        if not names:
            return [("", content)]
        return [(n, z.read(n)) for n in sorted(names)]


def parse(content: bytes, scheme_pattern: re.Pattern) -> ParsedSheet:
    found = []
    errors = []
    for member, data in workbooks(content):
        try:
            wb = CalamineWorkbook.from_filelike(io.BytesIO(data))
        except Exception as e:
            errors.append(f"{member or 'file'}: not a readable workbook: {type(e).__name__}: {e}")
            continue
        try:
            found.append((member, wb, find_sheet(wb, scheme_pattern)))
        except LayoutUnknown as e:
            if not str(e).startswith("0 sheets"):
                errors.append(f"{member + ': ' if member else ''}{e}")
    if len(found) != 1:
        raise LayoutUnknown("; ".join(errors) if errors and not found else
                            f"{len(found)} workbooks/sheets match {scheme_pattern.pattern!r}: {[(m, n) for m, _, n in found][:5]}")
    member, wb, (name, rows) = found[0]
    ps = read(name, rows, AS_OF, NEVER, NEVER)
    scale = unit_scale(ps.value_header)
    if scale == 1:  # no unit in the column header: some AMCs state it in the title, e.g. '(Market value in Lacs)'
        title = " ".join(str(c) for r in rows[:10] for c in r if c not in ("", None))
        m = re.search(r"(?:market\s*value|amount|rs\.?|₹)[^()]{0,25}in\s*(lacs?|lakhs?|crores?)", title, re.I)
        if m:
            scale = unit_scale(m.group(1))
            ps.notes.append(f"unit from title: {m.group(0)!r}")
    gw = ps.grand_total.weight
    if gw is None:  # UTI's closing total has no weight: the positions' own weights tell fraction from percent
        sw = sum((p.weight or Decimal(0)) for p in ps.positions)
        if abs(sw - 1) < Decimal("0.05") or abs(sw - 100) < Decimal("5"):
            gw = Decimal(1) if abs(sw - 1) < Decimal("0.05") else Decimal(100)
            ps.notes.append(f"no GRAND TOTAL weight; weights sum to {sw}, read as {'fractions' if gw == 1 else '%'}")
        else:
            raise LayoutUnknown(f"{name}: GRAND TOTAL has no weight and positions sum to {sw}; cannot tell fraction from percent")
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
    # Some sheets mix units: e.g. Groww writes futures weights in % while every other row is a fraction. The value
    # column decides: a row whose weight is exactly 100x its value / AUM is read as a percentage, and flagged.
    aum = ps.grand_total.market_value
    if aum:
        fixed = []
        for p in ps.positions:
            if p.weight is None:
                continue
            implied = p.market_value / aum
            tol = max(Decimal("0.00002"), abs(implied) * Decimal("0.01"))
            if abs(p.weight - implied) > tol and abs(p.weight / 100 - implied) <= tol:
                p.weight = p.weight / 100
                fixed.append(p.row)
        if fixed:
            ps.flags.append(f"rows {', '.join(map(str, fixed[:12]))}{' …' if len(fixed) > 12 else ''} give the weight in % while the "
                            f"sheet uses fractions (value ÷ AUM confirms); read as %")
    ps.scheme_label = name
    if member:
        ps.sheet = f"{member}!{name}"[:200]
    ps.notes.append(f"values x {scale} from header {ps.value_header!r}; weights / {wdiv}")
    return ps
