"""Golden tests for LIC and Aditya Birla E Tier I portfolio files (real files, fetched 24 Nov 2026).

Expected values were read directly from the source cells (row numbers are 1-based spreadsheet rows).
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa

from nps import config, raw_store
from nps.db import DB
from nps.jobs.holdings import LoadSummary, load_file
from nps.normalise import gates
from nps.parsers.pf_portfolio import family_from_label, parse
from nps.parsers.pf_sheet import LayoutUnknown

G = Path(__file__).parent / "golden"
FAM = "SCHEME E - TIER I"


def sheet(pf, month):
    return parse(pf, (G / pf / month / "source.xlsx").read_bytes(), FAM)[FAM]


def test_lic_oct_2026():
    ps = sheet("lic", "2026-10")
    assert ps.as_of == date(2026, 10, 30)
    assert ps.grand_total.market_value == Decimal("75847118849.11")
    assert ps.nav == Decimal("42.7943")
    by_row = {p.row: p for p in ps.positions}
    icici = by_row[10]  # row 10: ICICI BANK LTD.
    assert (icici.raw_isin, icici.quantity, icici.market_value) == ("INE090A01021", Decimal("3868599.000"), Decimal("5408301402.00"))
    assert icici.weight == Decimal("0.07130529786845637")
    treps = next(p for p in ps.positions if p.kind == "treps")
    assert treps.row == 119 and treps.market_value == Decimal("109464077.69") and treps.quantity is None
    assert sum(p.market_value for p in ps.positions) == ps.grand_total.market_value
    # Tata Motors demerger is visible: both entities with the same share count
    tm = {p.raw_isin: p.quantity for p in ps.positions if "TATA MOTORS" in p.raw_name}
    assert tm == {"INE1TAE01010": Decimal("522359.000"), "INE155A01022": Decimal("522359.000")}


def test_lic_jul_2026_weights_slightly_under_100_but_within_tolerance():
    ps = sheet("lic", "2026-07")
    sw = sum(p.weight for p in ps.positions)
    assert Decimal("0.995") < sw < Decimal("1")  # 99.8916%


def test_aditya_birla_oct_2026_layout_quirks():
    ps = sheet("aditya_birla", "2026-10")
    assert ps.as_of == date(2026, 10, 30) and ps.sheet == "Port_E1"
    by_row = {p.row: p for p in ps.positions}
    page = by_row[80]  # row 80 has a stray 'CBL' in column A; ISIN is in column B
    assert (page.raw_isin, page.raw_name, page.quantity) == ("INE761H01022", "PAGE INDUSTRIES LTD", Decimal("5250.000"))
    assert by_row[91].kind == "treps" and by_row[91].weight == Decimal("0.0")  # the source's 0% TREPS cell
    assert by_row[92].kind == "mf_aggregate" and by_row[96].kind == "nca"
    assert sum(p.market_value for p in ps.positions) == ps.grand_total.market_value == Decimal("31562360576.38")


def test_gate_loads_aditya_birla_oct_with_flag_naming_the_treps_cell():
    # operator decision 24 Nov 2026: a gap explained by <= 3 bad weight cells loads, flagged
    ps = sheet("aditya_birla", "2026-10")
    g = gates.check(ps, {p.row: (i + 1, True) for i, p in enumerate(ps.positions)})
    assert g.passed and g.failures == []
    assert len(g.flags) == 1 and "99.0498%" in g.flags[0] and "rows 91" in g.flags[0]
    assert [d["row"] for d in g.diagnosis] == [91]
    assert g.diagnosis[0]["value_over_aum_pct"] == "0.9502"
    assert ps.positions[[p.row for p in ps.positions].index(91)].weight == Decimal("0.0")  # stored as disclosed


def test_gate_still_quarantines_when_too_many_cells_disagree():
    ps = sheet("aditya_birla", "2026-10")
    for p in ps.positions[:4]:
        p.weight = Decimal("0")  # four wrong cells: more than 3 cannot be explained away
    g = gates.check(ps, {p.row: (i + 1, True) for i, p in enumerate(ps.positions)})
    assert not g.passed and "more than 3" in g.failures[0]


def test_gate_still_quarantines_when_rows_are_missing():
    ps = sheet("aditya_birla", "2026-08")
    ps.positions = ps.positions[5:]  # dropped rows: value no longer matches AUM
    g = gates.check(ps, {p.row: (i + 1, True) for i, p in enumerate(ps.positions)})
    assert not g.passed


def test_gate_passes_clean_month():
    ps = sheet("aditya_birla", "2026-08")
    g = gates.check(ps, {p.row: (i + 1, True) for i, p in enumerate(ps.positions)})
    assert g.passed, g.failures


@pytest.mark.parametrize("label,fam", [
    ("NPS TRUST A/C LIC PENSION FUND SCHEME E - TIER I", "SCHEME E - TIER I"),
    ("Scheme E TIER I", "SCHEME E - TIER I"),
    ("Scheme E - Tier II", "SCHEME E - TIER II"),
    ("SCHEME C - TIER 1", "SCHEME C - TIER I"),
    ("Scheme Tax Saver - Tier II", None),
])
def test_family_from_label(label, fam):
    assert family_from_label(label) == fam


def test_wrong_fund_or_bad_bytes_is_layout_unknown():
    with pytest.raises(LayoutUnknown):
        parse("lic", (G / "aditya_birla" / "2026-10" / "source.xlsx").read_bytes(), FAM)
    with pytest.raises(LayoutUnknown):
        parse("lic", b"<html>not a workbook</html>", FAM)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    d = DB(f"sqlite:///{tmp_path / 't.db'}")
    with d.engine.begin() as c:  # minimal master rows the loader expects
        for pfm, name in (("PFM003", "LIC Pension Fund Ltd."), ("PFM010", "Aditya Birla")):
            c.execute(d.t.pension_fund.insert().values(pfm_id=pfm, name=name))
            c.execute(d.t.scheme.insert().values(scheme_key=f"{pfm}:{FAM}", pfm_id=pfm, family=FAM, asset_class="E", tier="I"))
    return d


def _store(db, pf, month):
    body = (G / pf / month / "source.xlsx").read_bytes()
    return raw_store.store(db, f"pf_{pf}", httpx.Response(200, content=body, request=httpx.Request("GET", f"https://x/{pf}/{month}.xlsx")))


def test_loader_stores_holdings_and_is_idempotent(db):
    s = LoadSummary()
    load_file(db, "lic", _store(db, "lic", "2026-10"), FAM, s)
    load_file(db, "lic", _store(db, "lic", "2026-10"), FAM, s)
    assert s.loaded == ["lic SCHEME E - TIER I 2026-10"] and len(s.skipped) == 1
    with db.engine.connect() as c:
        n, total = c.execute(sa.text("select count(*), sum(market_value_paise) from holding")).one()
        aum = c.execute(sa.text("select aum_paise from scheme_month")).scalar()
        icici = c.execute(sa.text("select h.quantity_e3, h.market_value_paise, h.source_row from holding h "
                                  "join instrument i using(instrument_id) where i.isin='INE090A01021'")).one()
    assert n == 101 and total == aum == 7584711884911
    assert tuple(icici) == (3868599000, 540830140200, 10)


def test_loader_loads_flagged_month_and_records_the_flag(db):
    s = LoadSummary()
    load_file(db, "aditya_birla", _store(db, "aditya_birla", "2026-10"), FAM, s)
    assert s.loaded == ["aditya_birla SCHEME E - TIER I 2026-10 (flagged)"] and s.quarantined == []
    with db.engine.connect() as c:
        status, reason = c.execute(sa.text("select status, reason from portfolio_file")).one()
        assert status == "loaded" and reason.startswith("loaded with flag:")
        assert c.execute(sa.text("select pct_aum_e6 from holding where source_row = 91")).scalar() == 0


def test_loader_rechecks_a_previously_quarantined_file(db, monkeypatch):
    monkeypatch.setattr(gates, "MAX_EXPLAINED_ROWS", 0)  # behave like the old strict rule
    s = LoadSummary()
    stored = _store(db, "aditya_birla", "2026-10")
    load_file(db, "aditya_birla", stored, FAM, s)
    assert len(s.quarantined) == 1
    with db.engine.connect() as c:
        assert c.execute(sa.text("select count(*) from holding")).scalar() == 0
    monkeypatch.setattr(gates, "MAX_EXPLAINED_ROWS", 3)
    load_file(db, "aditya_birla", stored, FAM, s)
    assert s.loaded == ["aditya_birla SCHEME E - TIER I 2026-10 (flagged)"]
    with db.engine.connect() as c:
        assert c.execute(sa.text("select count(*), max(status) from portfolio_file")).one() == (1, "loaded")
        assert c.execute(sa.text("select count(*) from quarantine where resolved_at is null")).scalar() == 0
        assert c.execute(sa.text("select count(*) from holding")).scalar() == 84


def test_duplicate_isin_same_price_is_combined_and_flagged():
    from nps.parsers.pf_sheet import Position
    ps = sheet("aditya_birla", "2026-08")
    base = next(p for p in ps.positions if p.kind == "isin")
    lot = Position(row=999, section=base.section, raw_name=base.raw_name, raw_isin=base.raw_isin, industry=base.industry,
                   quantity=base.quantity / 10, market_value=base.market_value / 10, weight=None, rating=None, kind="isin")
    ps.positions.append(lot)
    ps.grand_total.market_value += lot.market_value
    inst = {p.row: (i + 1, True) for i, p in enumerate(ps.positions)}
    inst[999] = inst[base.row]
    g = gates.check(ps, inst)
    assert g.passed and g.combine == [(base.row, 999)] and any("same price" in f for f in g.flags)
    lot.market_value *= 2  # same ISIN, different price: still a failure
    g = gates.check(ps, inst)
    assert not g.passed and "twice" in g.failures[-1]


@pytest.mark.parametrize("code,ok", [("INE090A01021", True), ("INE040A01034", True), ("INF200K01TK5", True),
                                     ("INE2OVN25015", True), ("INTREP030826", False), ("INE090A01022", False), ("INLOHIACORPL", False)])
def test_isin_check_digit(code, ok):
    from nps.parsers.pf_sheet import isin_valid
    assert isin_valid(code) is ok
