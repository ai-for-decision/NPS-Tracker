"""Golden tests for mutual-fund portfolio layouts (real files, Oct 2026)."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from nps.parsers.mf_portfolio import parse, unit_scale
from nps.parsers.pf_sheet import LayoutUnknown

G = Path(__file__).parent / "golden" / "mf"


def test_helios_lakhs_and_percent_weights():
    ps = parse((G / "helios_smallcap_2026-10.xlsx").read_bytes(), re.compile(r"Helios Small Cap Fund", re.I))
    assert ps.as_of == date(2026, 10, 31)
    # GRAND TOTAL (AUM) 189629.41 lakh = ₹1,896,294.1 ... x 1e5
    assert ps.grand_total.market_value == Decimal("18962941000.00")
    assert ps.grand_total.weight == Decimal("1")  # 100 -> 1
    ather = next(p for p in ps.positions if p.raw_isin == "INE0LEZ01016")  # row 9: 234615 sh, 4119.84 lakh, 2.17%
    assert (ather.quantity, ather.market_value, ather.weight) == (Decimal("234615.000"), Decimal("411984000.00"), Decimal("0.0217"))
    assert sum(p.market_value for p in ps.positions) == ps.grand_total.market_value


def test_quantum_picks_small_cap_sheet_and_reconciles():
    ps = parse((G / "quantum_all_funds_2026-10.xlsx").read_bytes(), re.compile(r"^Quantum Small Cap Fund", re.I))
    assert ps.sheet == "QSCAPF" and ps.as_of == date(2026, 10, 31)
    assert sum(p.market_value for p in ps.positions) == ps.grand_total.market_value
    assert {p.kind for p in ps.positions} == {"isin", "treps", "nca"}  # 'Total of all Equity' is a total, not a holding


def test_wrong_scheme_is_layout_unknown():
    with pytest.raises(LayoutUnknown):
        parse((G / "helios_smallcap_2026-10.xlsx").read_bytes(), re.compile(r"Nippon India Small Cap", re.I))


@pytest.mark.parametrize("h,s", [("Market/Fair Value\n( Rs. in Lacs)", 100000), ("Market Value (In Rs. lakh)", 100000),
                                 ("Market Value (Rs. Crore)", 10000000), ("Market Value", 1)])
def test_unit_scale(h, s):
    assert unit_scale(h) == s
