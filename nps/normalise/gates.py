"""C8 load gates. A portfolio sheet loads only if every gate passes; otherwise it is quarantined
with the reasons. Totals are never adjusted to make a gate pass.

- weight_sum: sum of disclosed weights within 100% +/- 0.5%
- value_vs_aum: sum of position values within 1% of the GRAND TOTAL (AUM)
- mapped: at least 98% of absolute value mapped to an instrument
- as_of: the statement date falls in the last 7 days of a month
- no_duplicates: an instrument appears at most once per sheet
For a failing weight_sum, `diagnosis` lists rows whose disclosed weight disagrees with value / AUM
by more than 0.01 percentage points, so the operator can see exactly which cells are off.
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


@dataclass
class GateResult:
    passed: bool
    sum_weight: Decimal
    sum_value: Decimal
    aum: Decimal
    mapped_share: Decimal
    failures: list[str] = field(default_factory=list)
    diagnosis: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"passed": self.passed, "sum_weight_pct": str((self.sum_weight * 100).quantize(Decimal("0.0001"))),
                "sum_value_vs_aum_pct": str((self.sum_value / self.aum * 100).quantize(Decimal("0.0001"))) if self.aum else None,
                "mapped_pct": str((self.mapped_share * 100).quantize(Decimal("0.01"))),
                "failures": self.failures, "weight_diagnosis": self.diagnosis}


def check(ps: ParsedSheet, instrument_by_row: dict[int, tuple[int, bool]]) -> GateResult:
    aum = ps.grand_total.market_value or Decimal(0)
    sw = sum((p.weight or Decimal(0)) for p in ps.positions)
    sv = sum(p.market_value for p in ps.positions)
    total_abs = sum(abs(p.market_value) for p in ps.positions) or Decimal(1)
    mapped_abs = sum(abs(p.market_value) for p in ps.positions if instrument_by_row.get(p.row, (None, False))[1])
    res = GateResult(True, sw, sv, aum, mapped_abs / total_abs)
    if abs(sw - 1) > WEIGHT_TOL:
        res.failures.append(f"weights sum to {sw * 100:.4f}% (allowed 100% ± 0.5%)")
        if aum:
            for p in ps.positions:
                implied = p.market_value / aum
                if p.weight is None or abs(p.weight - implied) > ROW_WEIGHT_TOL:
                    res.diagnosis.append({"row": p.row, "name": p.raw_name,
                                          "disclosed_pct": None if p.weight is None else str((p.weight * 100).quantize(Decimal("0.0001"))),
                                          "value_over_aum_pct": str((implied * 100).quantize(Decimal("0.0001")))})
    if not aum or abs(sv - aum) > VALUE_TOL * abs(aum):
        res.failures.append(f"positions total ₹{sv:,.2f} vs AUM ₹{aum:,.2f} (allowed ±1%)")
    if res.mapped_share < MAPPED_MIN:
        unmapped = [p.raw_name for p in ps.positions if not instrument_by_row.get(p.row, (None, False))[1]]
        res.failures.append(f"only {res.mapped_share * 100:.2f}% of value mapped (need 98%); unmapped: {unmapped[:10]}")
    last = calendar.monthrange(ps.as_of.year, ps.as_of.month)[1]
    if ps.as_of.day < last - 6:
        res.failures.append(f"statement date {ps.as_of} is not near a month end")
    seen: dict[int, int] = {}
    for p in ps.positions:
        iid = instrument_by_row.get(p.row, (None, False))[0]
        if iid is not None and iid in seen:
            res.failures.append(f"instrument on rows {seen[iid]} and {p.row} twice ({p.raw_name})")
        if iid is not None:
            seen.setdefault(iid, p.row)
    res.passed = not res.failures
    return res
