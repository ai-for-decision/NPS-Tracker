"""Shared reader for PFRDA-style monthly portfolio sheets (deterministic; no guessing).

A sheet has: a few label rows (fund, scheme, "as on" date), one header row with ISIN / name /
industry / quantity / market value / % of portfolio, then position rows, section headings,
"Sub Total" rows and a "GRAND TOTAL" row whose market value is the AUM.

Columns are found by header label, never by position. Every position keeps its 1-based
spreadsheet row so reports can point to the exact source cell.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

_ISIN_SHAPE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")  # any country (MF multi-asset funds hold foreign stocks)


def isin_valid(code: str) -> bool:
    """Shape + ISO 6166 check digit (Luhn over letters expanded to numbers). Made-up codes such as
    Groww's 'INTREP030826' for TREPS fail here and fall back to the name."""
    if not _ISIN_SHAPE.match(code):
        return False
    digits = "".join(str(int(ch, 36)) for ch in code[:-1])
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            d = d - 9 if d > 9 else d
        total += d
    return (10 - total % 10) % 10 == int(code[-1])


class _IsinMatcher:  # keeps the ISIN_RE.match(...) call sites working
    @staticmethod
    def match(code: str) -> bool:
        return isin_valid(code)


ISIN_RE = _IsinMatcher()


class LayoutUnknown(ValueError):
    """The sheet doesn't look like a portfolio statement we know. Quarantine, never guess."""


@dataclass
class Position:
    row: int  # 1-based spreadsheet row
    section: str | None
    raw_name: str
    raw_isin: str
    industry: str | None
    quantity: Decimal | None
    market_value: Decimal  # rupees, 2 dp
    weight: Decimal | None  # fraction of portfolio as disclosed (0.0713 = 7.13%)
    rating: str | None
    kind: str  # isin | treps | nca | cash | mf_aggregate | other


@dataclass
class Total:
    row: int
    label: str
    market_value: Decimal | None
    weight: Decimal | None


@dataclass
class ParsedSheet:
    sheet: str
    fund_label: str | None
    scheme_label: str | None
    as_of: date
    positions: list[Position]
    subtotals: list[Total]
    grand_total: Total
    nav: Decimal | None = None
    notes: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)  # parser decisions the operator should see (shown with the load)
    value_header: str = ""
    weight_header: str = ""


HEADER_KEYS = {
    "isin": re.compile(r"^isin", re.I),
    "name": re.compile(r"^(particulars|name\s+of\s+(the\s+)?instrument|security\s+name|name\s+of\s+(the\s+)?security)", re.I),
    "industry": re.compile(r"^industry", re.I),
    "quantity": re.compile(r"^quantity", re.I),
    "value": re.compile(r"(market|mkt\.?)[\s-]*(/\s*fair\s*)?value", re.I),
    "weight": re.compile(r"(%|percentage)\s*(of\s*portfolio|(to|of)\s*(nav|net\s*assets?|aum))", re.I),
    "rating": re.compile(r"^rating", re.I),
}
NON_ISIN_KINDS = [
    ("treps", re.compile(r"\bTREPS\b|tri[- ]?party repo|clearing corporation of india|\b(reverse\s+)?repo\b", re.I)),
    ("nca", re.compile(r"net current assets?|net receivables?", re.I)),
    ("cash", re.compile(r"^cash\b|cash\s*/\s*cash equivalent|cash margin|margin amount|\b(fixed|term) deposit|\(duration \d+ days\)", re.I)),
    ("mf_aggregate", re.compile(r"money market mutual funds?", re.I)),
]
TOTAL_RE = re.compile(r"\b(sub\s*-?\s*total|grand\s+total|gross\s+total)\b|^\s*total\b", re.I)
GRAND_RE = re.compile(r"\bgrand\s+total\b|^\s*total\s+net\s+assets\b", re.I)  # HSBC: "Total Net Assets as on ..."


def to_dec(v, places: str | None = None) -> Decimal | None:
    """Excel numbers arrive as floats; go via repr so 0.1 stays 0.1, then optionally quantize."""
    if v is None or v == "" or (isinstance(v, str) and v.strip().lower() in ("", "nil", "-", "na")):
        return None
    try:
        d = Decimal(repr(v)) if isinstance(v, float) else Decimal(str(v).replace(",", "").strip())
    except Exception:
        return None
    return d.quantize(Decimal(places), rounding=ROUND_HALF_UP) if places else d


def parse_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = re.sub(r"([A-Za-z])(\d{4})\b", r"\1 \2", str(v).strip())  # 'July2026' -> 'July 2026' (Sundaram)
    s = re.sub(r"\b([A-Za-z])([A-Za-z]{2,8})\b", lambda m: m.group(1).upper() + m.group(2).lower(), s)  # 'MAY 31, 2026'
    for pat, fmt in [(r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d"), (r"\d{2}-\d{2}-\d{4}", "%d-%m-%Y"),
                     (r"\d{2}/\d{2}/\d{4}", "%d/%m/%Y"), (r"[A-Z][a-z]{2} \d{1,2},\s?\d{4}", "%b %d,%Y"),
                     (r"[A-Z][a-z]{3,8} \d{1,2},\s?\d{4}", "%B %d,%Y"), (r"\d{2}-[A-Za-z]{3}-\d{4}", "%d-%b-%Y"),
                     (r"\d{1,2} [A-Z][a-z]{3,8} \d{4}", "%d %B %Y"), (r"\d{1,2} [A-Z][a-z]{2} \d{4}", "%d %b %Y")]:
        m = re.search(pat, s)
        if m:
            try:
                return datetime.strptime(m.group(0).replace(", ", ","), fmt).date()
            except ValueError:
                continue
    return None


def _cell_text(r: list, j: int) -> str:
    return str(r[j]).strip() if j < len(r) and r[j] not in (None, "") else ""


def read(sheet: str, rows: list[list], as_of_label: re.Pattern, scheme_label: re.Pattern,
         fund_label: re.Pattern) -> ParsedSheet:
    # ---- labels above the table
    as_of = scheme = fund = None
    header_row = None
    for i, r in enumerate(rows[:20]):
        texts = [str(c).strip() for c in r if c not in (None, "")]
        line = " ".join(texts)
        if header_row is None and sum(1 for k in ("isin", "quantity", "value") if any(HEADER_KEYS[k].search(t) for t in texts)) == 3:
            header_row = i
            break
        for j, c in enumerate(r):
            t = str(c).strip() if c not in (None, "") else ""
            if not t:
                continue
            after = [x for x in r[j + 1:] if x not in (None, "")]
            if as_of is None and as_of_label.search(t):
                as_of = parse_date(t) or (parse_date(after[0]) if after else None)
            if scheme is None and scheme_label.search(t):
                rest = scheme_label.sub("", t).strip(" :")
                scheme = rest or (str(after[0]).strip() if after else None)
            if fund is None and fund_label.search(t):
                rest = fund_label.sub("", t).strip(" :")
                fund = rest or (str(after[0]).strip() if after else None)
    if header_row is None:
        raise LayoutUnknown(f"{sheet}: no header row with ISIN, Quantity and Market Value in the first 20 rows")
    if as_of is None:
        raise LayoutUnknown(f"{sheet}: 'as on' date not found above the table")

    cols: dict[str, int] = {}
    for j, c in enumerate(rows[header_row]):
        t = str(c).strip() if c not in (None, "") else ""
        for k, pat in HEADER_KEYS.items():
            if t and k not in cols and pat.search(t):
                cols[k] = j
    missing = [k for k in ("isin", "name", "quantity", "value", "weight") if k not in cols]
    if missing:
        raise LayoutUnknown(f"{sheet}: header row {header_row + 1} lacks columns {missing}")

    positions: list[Position] = []
    subtotals: list[Total] = []
    grand: Total | None = None
    section: str | None = None
    nav: Decimal | None = None
    label_cols = sorted({cols["name"], cols["isin"], 0, 1, 2} - {cols["value"], cols["weight"]})
    for i in range(header_row + 1, len(rows)):
        r = rows[i]
        row_no = i + 1
        isin = _cell_text(r, cols["isin"]).upper()
        name = _cell_text(r, cols["name"])
        labels = [x for x in (_cell_text(r, j) for j in label_cols) if x]
        label = " ".join(labels)
        mv = to_dec(r[cols["value"]] if cols["value"] < len(r) else None, "0.01")
        if isinstance(r[cols["value"]] if cols["value"] < len(r) else None, str):
            mv = None  # a repeated header like 'Market Value'
        wt = to_dec(r[cols["weight"]] if cols["weight"] < len(r) else None)
        if grand is None and TOTAL_RE.search(label):
            # totals in some files put the value under the quantity column; only use the value column
            t = Total(row_no, label, mv, wt)
            if GRAND_RE.search(label):
                grand = t
            else:
                subtotals.append(t)
            continue
        if grand is not None:
            if re.search(r"NAV PER UNIT", label, re.I) and nav is None:
                nums = [to_dec(x) for x in r if isinstance(x, (int, float))]
                nav = nums[0] if nums else None
            continue
        if mv is None:
            if label and not ISIN_RE.match(isin):
                section = label  # a heading row
            continue
        if ISIN_RE.match(isin):
            kind = "isin"
        else:
            kind = next((k for k, pat in NON_ISIN_KINDS if pat.search(label) or pat.search(isin)), "other")
        if kind == "other" and not name and not isin:
            # no name and no ISIN: never a holding. Zeros are 'nil' filler; anything else is an unlabelled
            # subtotal (e.g. DSP repeats the TREPS line). The value-vs-AUM gate catches any mistake here.
            if mv != 0:
                subtotals.append(Total(row_no, "(unlabelled subtotal)", mv, wt))
            continue
        if kind == "other" and mv == 0 and not ISIN_RE.match(isin):
            section = label or section  # a heading printed with zero amounts, e.g. 'Preference Shares 0 0 0'
            continue
        qty = to_dec(r[cols["quantity"]] if cols["quantity"] < len(r) else None, "0.001") if kind == "isin" else None
        rating = _cell_text(r, cols["rating"]) if "rating" in cols else ""
        positions.append(Position(
            row=row_no, section=section, raw_name=name or label, raw_isin=isin if kind == "isin" else isin[:40],
            industry=_cell_text(r, cols["industry"]) if "industry" in cols else None,
            quantity=qty, market_value=mv, weight=wt,
            rating=rating if rating and rating not in ("0", "0.0", "NA") else None, kind=kind,
        ))
    if grand is None:
        raise LayoutUnknown(f"{sheet}: no GRAND TOTAL row")
    if grand.market_value is None:
        raise LayoutUnknown(f"{sheet}: GRAND TOTAL has no market value in the value column")
    hdr = rows[header_row]
    return ParsedSheet(sheet, fund, scheme, as_of, positions, subtotals, grand, nav,
                       value_header=str(hdr[cols["value"]]), weight_header=str(hdr[cols["weight"]]))
