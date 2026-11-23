"""C8 load gates. A portfolio sheet loads only if every gate passes; otherwise it is quarantined
with the reasons. Totals are never adjusted to make a gate pass.

- weight_sum: sum of disclosed weights within 100% +/- 0.5%
- value_vs_aum: sum of position values within 1% of the GRAND TOTAL (AUM)
- mapped: at least 98% of absolute value mapped to an instrument
- as_of: the statement date falls in the last 7 days of a month
- no_duplicates: an instrument appears at most once per sheet, except the same ISIN at the same
  per-unit price (one security disclosed in lots, e.g. ICICI's Bagmane REIT): those rows are added
  together and the month is flagged (pending operator review, 24 Nov 2026)
For a failing weight_sum, `diagnosis` lists rows whose disclosed weight disagrees with value / AUM
by more than 0.01 percentage points, so the operator can see exactly which cells are off.
Explained gaps (operator decision, 24 Nov 2026): if at most 3 such rows exist and replacing just
their disclosed weights with value / AUM brings the sum within 100% +/- 0.5%, the sheet passes with
a flag naming those rows. Stored disclosed weights are never changed.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from decimal import Decimal

from nps.parsers.pf_sheet import ParsedSheet

WEIGHT_TOL = Decimal("0.005")
VALUE_TOL = Decimal("0.01")
MAPPED_MIN = Decimal("0.98")
ROW_WEIGHT_TOL = Decimal("0.0001")
MAX_EXPLAINED_ROWS = 3
SAME_PRICE_TOL = Decimal("0.0001")  # 0.01% of price: duplicate ISIN rows at the same price are one security in lots


@dataclass
class GateResult:
    passed: bool
    sum_weight: Decimal
    sum_value: Decimal
    aum: Decimal
    mapped_share: Decimal
    failures: list[str] = field(default_factory=list)
    diagnosis: list[dict] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)  # passed, but the operator should see this
    combine: list[tuple[int, int]] = field(default_factory=list)  # (first row, duplicate row) to add together

    def as_dict(self) -> dict:
        return {"passed": self.passed, "sum_weight_pct": str((self.sum_weight * 100).quantize(Decimal("0.0001"))),
                "sum_value_vs_aum_pct": str((self.sum_value / self.aum * 100).quantize(Decimal("0.0001"))) if self.aum else None,
                "mapped_pct": str((self.mapped_share * 100).quantize(Decimal("0.01"))),
                "failures": self.failures, "flags": self.flags, "weight_diagnosis": self.diagnosis}


def check(ps: ParsedSheet, instrument_by_row: dict[int, tuple[int, bool]]) -> GateResult:
    aum = ps.grand_total.market_value or Decimal(0)
    sw = sum((p.weight or Decimal(0)) for p in ps.positions)
    sv = sum(p.market_value for p in ps.positions)
    total_abs = sum(abs(p.market_value) for p in ps.positions) or Decimal(1)
    mapped_abs = sum(abs(p.market_value) for p in ps.positions if instrument_by_row.get(p.row, (None, False))[1])
    res = GateResult(True, sw, sv, aum, mapped_abs / total_abs)
    if abs(sw - 1) > WEIGHT_TOL:
        bad = []
        if aum:
            for p in ps.positions:
                implied = p.market_value / aum
                if p.weight is None or abs(p.weight - implied) > ROW_WEIGHT_TOL:
                    bad.append(p)
                    res.diagnosis.append({"row": p.row, "name": p.raw_name,
                                          "disclosed_pct": None if p.weight is None else str((p.weight * 100).quantize(Decimal("0.0001"))),
                                          "value_over_aum_pct": str((implied * 100).quantize(Decimal("0.0001")))})
        # Operator decision 24 Nov 2026: a gap fully explained by at most MAX_EXPLAINED_ROWS rows whose
        # disclosed weight disagrees with value / AUM may load, with those rows flagged.
        explained = sw - sum((p.weight or Decimal(0)) for p in bad) + sum(p.market_value / aum for p in bad) if aum else None
        if bad and len(bad) <= MAX_EXPLAINED_ROWS and explained is not None and abs(explained - 1) <= WEIGHT_TOL:
            res.flags.append(f"disclosed weights sum to {sw * 100:.4f}%; the gap is explained by {len(bad)} row(s) whose "
                             f"disclosed weight disagrees with value ÷ AUM (rows {', '.join(str(p.row) for p in bad)}); "
                             f"using value ÷ AUM for those rows gives {explained * 100:.4f}%")
        else:
            res.failures.append(f"weights sum to {sw * 100:.4f}% (allowed 100% ± 0.5%)"
                                + (f"; {len(bad)} rows disagree with value ÷ AUM (more than {MAX_EXPLAINED_ROWS} cannot be explained away)"
                                   if len(bad) > MAX_EXPLAINED_ROWS else ""))
    if not aum or abs(sv - aum) > VALUE_TOL * abs(aum):
        res.failures.append(f"positions total ₹{sv:,.2f} vs AUM ₹{aum:,.2f} (allowed ±1%)")
    if res.mapped_share < MAPPED_MIN:
        unmapped = [p.raw_name for p in ps.positions if not instrument_by_row.get(p.row, (None, False))[1]]
        res.failures.append(f"only {res.mapped_share * 100:.2f}% of value mapped (need 98%); unmapped: {unmapped[:10]}")
    last = calendar.monthrange(ps.as_of.year, ps.as_of.month)[1]
    if ps.as_of.day < last - 6:
        res.failures.append(f"statement date {ps.as_of} is not near a month end")
    seen: dict[int, object] = {}
    for p in ps.positions:
        iid = instrument_by_row.get(p.row, (None, False))[0]
        if iid is not None and iid in seen:
            first = seen[iid]
            same_price = (p.quantity and first.quantity and p.kind == "isin"
                          and abs(p.market_value / p.quantity - first.market_value / first.quantity)
                          <= SAME_PRICE_TOL * (first.market_value / first.quantity))
            if same_price:
                res.combine.append((first.row, p.row))
                res.flags.append(f"rows {first.row} and {p.row} are the same security ({p.raw_name}) at the same price "
                                 f"₹{p.market_value / p.quantity:,.4f}; combined into one holding")
            else:
                res.failures.append(f"instrument on rows {first.row} and {p.row} twice ({p.raw_name})")
        if iid is not None:
            seen.setdefault(iid, p)
    res.passed = not res.failures
    return res
