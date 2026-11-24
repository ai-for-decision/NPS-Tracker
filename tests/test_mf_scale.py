"""Mutual-fund scale-up: universe from AMFI, AMC adapters, multi-asset rules (debt, foreign, derivatives), UTI blocks.

Golden files (real, as fetched 24 Nov 2026) in tests/golden/mf_scale:
- navall_excerpt.txt: AMFI NAVAll.txt lines for UTI / Sundaram / PPFAS / Axis / Kotak in the followed categories
- uti_all_2026-10.zip: UTI's one-zip-of-everything, schemes stacked as blocks in one sheet, unit in the title
- dsp_monthend_2026-07.zip / -04.zip: DSP Multi Asset with index futures and gold ETCD long / short legs
- groww_all_2026-10.xlsx: Groww Multi Asset, futures weights written in % among fractions
- union_small_cap_2026-10.xlsx: one file per scheme, 'AS ON OCTOBER 31, 2026' in capitals
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from nps.normalise import gates
from nps.normalise.instruments import asset_type_for_isin, is_commodity, is_derivative
from nps.parsers import mf_portfolio
from nps.parsers.pf_sheet import Position, isin_valid, parse_date
from nps.sources import mf, mf_universe

G = Path(__file__).parent / "golden" / "mf_scale"
CFG = mf_universe.load_config()


def parse(name: str, scheme: str):
    ps = mf_portfolio.parse((G / name).read_bytes(), mf.name_pattern(scheme))
    return ps, gates.check(ps, {p.row: (i + 1, True) for i, p in enumerate(ps.positions)})


# ---------------------------------------------------------------- universe from AMFI
def test_universe_resolves_categories_direct_growth_and_tidies_names():
    schemes, notes = mf_universe.resolve((G / "navall_excerpt.txt").read_text(), CFG)
    by = {(s.amc, s.name): s for s in schemes}
    uti = {s.name: s for s in schemes if s.amc == "UTI Mutual Fund"}
    assert "UTI Flexi Cap Fund" in uti and "UTI Focused Fund" in uti  # 'UTI - Flexi Cap Fund.' / '(30 stocks)' tidied
    assert uti["UTI Innovation Fund"].category == "Innovation"  # new SEBI header 'Equity Schemes - Thematic Fund'
    assert ("PPFAS Mutual Fund", "Parag Parikh Flexi Cap Fund") in by
    assert by[("PPFAS Mutual Fund", "Parag Parikh Flexi Cap Fund")].amfi_code == "122639"  # Direct Plan, Growth only
    assert not any("global" in s.name.lower() or "fof" in s.name.lower() for s in schemes)  # overseas FoFs excluded
    assert any("Sundaram Small Cap Fund: more than one Direct-Growth code" in n for n in notes)
    assert {s.category for s in schemes} <= set(CFG["categories"])


@pytest.mark.parametrize("name,amc,family", [
    ("Axis Focused Fund", "Axis Mutual Fund", "Focused Fund"),
    ("BANDHAN MULTI ASSET ALLOCATION FUND", "Bandhan Mutual Fund", "Multi Asset Allocation Fund"),
    ("Invesco India Focused Fund", "Invesco Mutual Fund", "Focused Fund"),
    ("LIC MF Multi Asset Allocation Fund", "LIC Mutual Fund", "Multi Asset Allocation Fund"),
    ("Kotak Small Cap Fund", "Kotak Mahindra Mutual Fund", "Small Cap Fund"),
    ("Parag Parikh Flexi Cap Fund", "PPFAS Mutual Fund", "Parag Parikh Flexi Cap Fund"),
])
def test_family_drops_only_the_brand(name, amc, family):
    assert mf.family_of(name, amc) == family


@pytest.mark.parametrize("name,yes,no", [
    ("Axis Midcap Fund", ["AXIS MID CAP FUND (An open ended)", "axis-midcap-fund"], ["Axis Large & Midcap Fund"]),
    ("Union Innovation & Opportunities Fund", ["union-innovation-and-opportunities-fund-30-04-2026.xlsx"], []),
    ("Helios Large & Mid Cap Fund", ["helios-large-mid-cap-fund-monthly-portfolio.xlsx"], ["helios-mid-cap-fund-monthly"]),
    ("Nippon India Small Cap Fund", ["Nippon India Small Cap Fund"], ["Nippon India Nifty Smallcap 250 Index Fund"]),
])
def test_one_name_rule_for_links_and_sheet_titles(name, yes, no):
    p = mf.name_pattern(name)
    assert all(p.search(y) for y in yes) and not any(p.search(x) for x in no)


@pytest.mark.parametrize("text,month", [
    ("monthend-portfolio-january-31-2026.zip", date(2026, 1, 1)),  # not 2031
    ("monthend-portfolios_30-april-2026.zip", date(2026, 4, 1)),
    ("helios-mid-cap-fund-monthly-portfolio-as-on-30st-september-2026.xls", date(2026, 9, 1)),
    ("BOBBNPMF_Monthly_Portfolio_31-10-2026_1.xlsx", date(2026, 10, 1)),
    ("NIMF-MONTHLY-PORTFOLIO-31-Oct-26.xls", date(2026, 10, 1)),
    ("Monthly%20Portfolio-%20Sep%2030%202026.xlsx", date(2026, 9, 1)),
    ("monthly-portfolio-report-union-flexi-cap-fund-31.10.2026.xlsx", date(2026, 10, 1)),
])
def test_month_from_links(text, month):
    assert mf.month_from(text) == month


def test_dates_in_capitals():
    assert parse_date("MONTHLY PORTFOLIO STATEMENT OF UNION SMALL CAP FUND AS ON MAY 31, 2026") == date(2026, 5, 31)


# ---------------------------------------------------------------- instrument rules
@pytest.mark.parametrize("isin,name,kind", [
    ("INE040A01034", "HDFC Bank", "equity"),
    ("IN0020250075", "7.24% GOI 18082055", "govt_security"),  # real ISINs from the loaded files
    ("IN002025Z468", "364 Days Tbill (MD 19/02/2027)", "govt_security"),
    ("IN3520250082", "7.75% Chhattisgarh SDL 04022042", "govt_security"),
    ("IN9397D01014", "Bharti Airtel Limited - Partly Paid Shares", "equity"),  # IN9: partly paid, not government
    ("INE498L14GG2", "L&T Finance CP", "debt"),
    ("INE692A16KU1", "Union Bank of India CD", "debt"),
    ("INE237AD6125", "Kotak Mahindra Bank CD", "debt"),
    ("INE2R5L15013", "Liquid Gold Series", "debt"),
    ("INE2PB023011", "Raajmarg Infra Investment Trust", "reit_invit"),
    ("US67066G1040", "Nvidia Corp", "foreign_equity"),
    ("US4642863926", "iShares MSCI World ETF", "foreign_fund"),
    ("INF204KC1402", "Nippon India MF units", "mf_unit"),
])
def test_isin_rules(isin, name, kind):
    assert isin_valid(isin)
    assert asset_type_for_isin(isin, name) == kind


def _pos(name, kind="other", section=None, mv="1", industry=None, rating=None, isin=""):
    return Position(1, section, name, isin, industry, None, Decimal(mv), None, rating, kind)


def test_derivative_and_commodity_rules():
    assert is_derivative(_pos("Reliance Industries Limited November 2026 Future"))
    assert is_derivative(_pos("Interest Rate Swaps Pay Fix Receive Floating (23/10/2028)", section="Interest Rate Swaps"))
    assert is_derivative(_pos("Gold ETCD", section="COMMODITY - ARBITRAGE", rating="Commodity Futures", mv="-43519.97"))
    assert is_commodity(_pos("GOLD", section="COMMODITY - ARBITRAGE"))
    assert not is_commodity(_pos("Gold ETCD", section="COMMODITY - ARBITRAGE", rating="Commodity Futures"))
    assert not is_derivative(_pos("HDFC Bank", kind="isin", isin="INE040A01034"))


def test_two_cash_lines_add_up():
    a = Position(10, "Cash", "Cash Margin - CCIL", "", None, None, Decimal(60), Decimal("0.6"), None, "cash")
    b = Position(11, "Cash", "Cash Margin - CCIL", "", None, None, Decimal(40), Decimal("0.4"), None, "cash")
    from nps.parsers.pf_sheet import ParsedSheet, Total
    ps = ParsedSheet("s", None, None, date(2026, 10, 31), [a, b], [], Total(12, "GRAND TOTAL", Decimal(100), Decimal(1)))
    g = gates.check(ps, {10: (7, True), 11: (7, True)})
    assert g.passed and g.combine == [(10, 11)] and "both cash lines" in g.flags[0]


# ---------------------------------------------------------------- real files
def test_uti_blocks_title_unit_and_closing_total():
    ps, g = parse("uti_all_2026-10.zip", "UTI Flexi Cap Fund")
    assert ps.sheet.endswith("#UTI - Flexi Cap Fund.") and ps.as_of == date(2026, 10, 31)
    assert ps.grand_total.market_value == Decimal("223909484000.00")  # 2,23,909.48 lakh = ₹22,390.95 crore
    icici = next(p for p in ps.positions if p.raw_isin == "INE090A01021")
    assert icici.market_value > Decimal("1e10")  # lakh -> rupees applied from '(Market value in Lacs)'
    assert g.passed, g.failures
    with pytest.raises(mf_portfolio.LayoutUnknown):  # one block per scheme: a name that is not there is not guessed
        mf_portfolio.parse((G / "uti_all_2026-10.zip").read_bytes(), mf.name_pattern("UTI Imaginary Fund"))


def test_dsp_short_hedge_left_out_of_total_legs_kept_separate():
    ps, g = parse("dsp_monthend_2026-07.zip", "DSP Multi Asset Allocation Fund")
    assert g.passed and g.derivative_basis == "short_excluded"
    legs = [p for p in ps.positions if is_derivative(p)]
    assert sorted(p.market_value for p in legs if "ETCD" in p.raw_name) == [Decimal("-845918000.00"), Decimal("834915000.00")]
    assert any(p.raw_isin == "US67066G1040" and p.kind == "isin" for p in ps.positions)  # NVIDIA read as a security
    ps4, g4 = parse("dsp_monthend_2026-04.zip", "DSP Multi Asset Allocation Fund")
    assert g4.passed and g4.derivative_basis == "short_excluded"
    assert any(is_commodity(p) for p in ps4.positions)  # physical GOLD in the arbitrage section


def test_groww_mixed_weight_units_flagged_and_reconciled():
    ps, g = parse("groww_all_2026-10.xlsx", "Groww Multi Asset Allocation Fund")
    assert g.passed and g.derivative_basis == "all"
    assert any("give the weight in %" in f for f in g.flags)
    hul = next(p for p in ps.positions if p.raw_name.startswith("Hindustan Unilever") and is_derivative(p))
    assert hul.weight == pytest.approx(hul.market_value / ps.grand_total.market_value, abs=Decimal("0.00002"))


def test_union_per_scheme_file():
    ps, g = parse("union_small_cap_2026-10.xlsx", "Union Small Cap Fund")
    assert ps.as_of == date(2026, 10, 31) and g.passed
    assert abs(sum(p.weight for p in ps.positions) - 1) < Decimal("0.005")


def test_every_adapter_names_a_known_amfi_amc_and_unique_ids():
    ids = [a.manager_id for a in mf.ADAPTERS]
    assert len(ids) == len(set(ids)) and all(len(i) <= 10 for i in ids)
    assert {a.amfi_name for a in mf.ADAPTERS} <= set(CFG["amcs"])
