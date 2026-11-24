"""Nifty sectors: index lists from index-ETF holdings, SEBI industries from MF disclosures, one sector per stock.

Built on the real Nippon India monthly portfolio file for 31 Oct 2026 (113 sheets, incl. Nifty Bank BeES,
Nifty IT, Pharma, Auto, Realty, PSU Bank ETFs) and the Quantum / Helios files already used elsewhere.
"""

from datetime import date
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from nps import config, raw_store
from nps.api.app import create_app
from nps.compute import holding_change
from nps.compute.sectors import INDUSTRY_SECTOR, SECTOR_ORDER, UNKNOWN, classify
from nps.db import DB
from nps.jobs import sectors
from nps.jobs.holdings import LoadSummary, load_file

G = Path(__file__).parent / "golden"
NIPPON = G / "mf" / "nippon_all_funds_2026-10.xls"
OCT = date(2026, 10, 31)
KOTAK, AXIS, HDFC_BANK, INFY, HUL = "INE237A01036", "INE238A01034", "INE040A01034", "INE009A01021", "INE030A01027"


# ---------------------------------------------------------------- pure rules
@pytest.mark.parametrize("title,index", [
    ("RLMF757 NIPPON INDIA ETF NIFTY BANK BEES (An Open Ended Index Exchange Traded Fund)", "Nifty Bank"),
    ("RLMF754 NIPPON INDIA ETF NIFTY PSU BANK BEES", "Nifty PSU Bank"),
    ("IB68-Groww Nifty Private Bank ETF Portfolio as on 31-OCT-2026", "Nifty Private Bank"),
    ("RLMF805 Nippon India ETF Nifty IT (An open ended scheme replicating/ tracking NIFTY IT Index)", "Nifty IT"),
    ("IB41-Groww Nifty India Internet ETF", None),  # not Nifty IT
    ("IB23-GROWW NIFTY EV & NEW AGE AUTOMOTIVE ETF", None),  # not Nifty Auto
    ("RLMF822 Nippon India Nifty Auto ETF", "Nifty Auto"),
    ("IB26-Groww Nifty India Defence ETF FOF", None),
    ("IB56-Groww Nifty Capital Markets ETF FOF", None),  # a fund of funds holds ETF units, not the stocks
    ("ICICI Prudential Nifty Financial Services Ex-Bank ETF", None),
    ("Some Nifty Financial Services ETF", "Nifty Financial Services"),
    ("XYZ Nifty FMCG ETF", "Nifty FMCG"),
    ("XYZ Nifty Oil & Gas ETF", "Nifty Oil & Gas"),
    ("NIPPON INDIA INDEX FUND - NIFTY 50 PLAN", None),
])
def test_tracked_index_from_sheet_title(title, index):
    assert sectors.tracked_index(title) == index


def test_equity_isin():
    assert sectors.is_equity_isin(HDFC_BANK)
    assert not sectors.is_equity_isin("INE040A08377")  # HDFC Bank bond (security type 08)
    assert not sectors.is_equity_isin("INF204KB14I2")  # a mutual-fund unit
    assert not sectors.is_equity_isin("INE040A01035")  # bad check digit


def test_classify_priority_and_rollup():
    assert classify("x", ["Nifty Private Bank", "Nifty Financial Services"], "Banks").sector == "Nifty Bank"
    s = classify("x", ["Nifty Financial Services", "Nifty Bank"], "Banks")
    assert (s.sector, s.basis, s.index) == ("Nifty Bank", "index", "Nifty Bank")
    assert classify("x", ["Nifty PSU Bank"], None).sector == "Nifty Bank"
    assert classify("x", ["Nifty Financial Services", "Nifty IT"], None).sector == "Nifty IT"  # FS last
    s = classify("x", [], "DIVERSIFIED fmcg")  # case-blind
    assert (s.sector, s.basis, s.industry) == ("Nifty FMCG", "industry", "DIVERSIFIED fmcg")
    assert classify("x", [], "Electrical Equipment").sector == "Capital Goods"
    assert classify("x", [], None) .sector == UNKNOWN and classify("x", [], None).basis is None
    assert classify("x", [], "Something new").sector == UNKNOWN  # unmapped industry is never guessed


def test_every_mapped_sector_is_in_the_display_order():
    assert set(INDUSTRY_SECTOR.values()) <= set(SECTOR_ORDER)


def test_scan_real_file_index_lists_and_industries():
    members, inds, n = sectors.scan_workbook(NIPPON.read_bytes())
    assert n > 80
    bank = {m["isin"]: m for m in members if m["index_name"] == "Nifty Bank" and m["as_of"] == OCT}
    assert len(bank) == 14 and {KOTAK, AXIS, HDFC_BANK} <= set(bank)
    # the ETF and the index fund both track Nifty Bank: per source, weights sum to ~100% of the fund
    by_src: dict[str, int] = {}
    for m in members:
        if m["index_name"] == "Nifty Bank":
            by_src[m["source_scheme"]] = by_src.get(m["source_scheme"], 0) + m["weight_e6"]
    assert len(by_src) == 2 and all(98e6 < v <= 100.5e6 for v in by_src.values())
    it = {m["isin"] for m in members if m["index_name"] == "Nifty IT"}
    assert len(it) == 10 and INFY in it
    assert {m["index_name"] for m in members} >= {"Nifty Bank", "Nifty PSU Bank", "Nifty IT", "Nifty Pharma", "Nifty Auto", "Nifty Realty"}
    # every industry written in the real files maps to a sector (a new one would show up here)
    seen = {o["industry"] for o in inds}
    for f in (G / "mf" / "quantum_all_funds_2026-10.xlsx", G / "mf" / "helios_smallcap_2026-10.xlsx"):
        seen |= {o["industry"] for o in sectors.scan_workbook(f.read_bytes())[1]}
    assert len(seen) > 40
    assert [i for i in seen if i.casefold() not in INDUSTRY_SECTOR] == []


# ---------------------------------------------------------------- job + API on a DB
@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    db = DB(f"sqlite:///{tmp_path / 't.db'}")
    raw_store.store(db, "mf_nippon", httpx.Response(200, content=NIPPON.read_bytes(),
                                                    request=httpx.Request("GET", "https://x/NIMF-MONTHLY-PORTFOLIO-31-Oct-26.xls")))
    sk = "PFM003:SCHEME E - TIER I"
    with db.engine.begin() as c:
        c.execute(db.t.pension_fund.insert().values(pfm_id="PFM003", name="LIC Pension Fund", short_name="LIC"))
        c.execute(db.t.scheme.insert().values(scheme_key=sk, pfm_id="PFM003", family="SCHEME E - TIER I", asset_class="E", tier="I"))
    s = LoadSummary()
    for m in ("2026-09", "2026-10"):
        body = (G / "lic" / m / "source.xlsx").read_bytes()
        load_file(db, "lic", raw_store.store(db, "pf_lic", httpx.Response(200, content=body, request=httpx.Request("GET", f"https://x/{m}"))),
                  "SCHEME E - TIER I", s)
    holding_change.recompute(db)
    return db, sk


def test_refresh_loads_once_and_is_idempotent(env):
    db, _ = env
    r1 = sectors.refresh(db)
    assert r1["sector_files_scanned"] == 1 and "Nifty Bank 2026-10-31: 14" in r1["index_lists_added"]
    with db.engine.connect() as c:
        n_members = c.execute(sa.select(sa.func.count()).select_from(db.t.index_member)).scalar()
        hul = c.execute(sa.select(db.t.security_industry).where(db.t.security_industry.c.isin == HUL)).first()
        per = dict(c.execute(sa.select(db.t.index_member.c.index_name, sa.func.count()).group_by(db.t.index_member.c.index_name)).all())
    assert per == {"Nifty Bank": 14, "Nifty PSU Bank": 12, "Nifty IT": 10, "Nifty Pharma": 20, "Nifty Auto": 15, "Nifty Realty": 10}
    assert n_members == sum(per.values())
    assert hul.industry == "Diversified FMCG" and hul.as_of == OCT
    r2 = sectors.refresh(db)
    assert r2["sector_files_scanned"] == 0 and r2["index_lists_added"] == []


def test_tracker_sectors_and_subtotals_reconcile(env):
    db, sk = env
    sectors.refresh(db)
    t = TestClient(create_app(lambda: db)).get("/api/tracker", params={"scheme": sk, "months": 2}).json()
    rows = {r["isin"]: r for r in t["rows"] if r["isin"]}
    assert rows[KOTAK]["sector"] == "Nifty Bank" and rows[KOTAK]["sector_basis"] == "index"
    assert rows[KOTAK]["sector_index_as_of"] == "2026-10-31"
    assert rows[HUL]["sector"] == "Nifty FMCG" and rows[HUL]["sector_basis"] == "industry" and rows[HUL]["sebi_industry"] == "Diversified FMCG"
    # non-equity lines keep their category as their group
    assert all(r["sector"] == r["group"] for r in t["rows"] if r["group"] != "Equity")
    for m in t["months"]:
        eq = t["group_totals"]["Equity"][m]["w"]
        by_sector = sum(v[m]["w"] for k, v in t["sector_totals"].items() if k in SECTOR_ORDER and m in v)
        assert by_sector == pytest.approx(eq, abs=1e-5)  # sectors split equity exactly
        assert sum(v[m]["w"] for v in t["sector_totals"].values() if m in v) == pytest.approx(t["grand"][m]["w"], abs=1e-5)
    assert set(t["sector_totals"]) <= set(t["sector_order"])


def test_company_and_lookthrough_carry_sector(env):
    db, sk = env
    sectors.refresh(db)
    client = TestClient(create_app(lambda: db))
    hit = next(h for h in client.get("/api/company/search", params={"q": "kotak mahindra bank"}).json() if h["isin"] == KOTAK)
    inst = client.get(f"/api/company/{hit['instrument_id']}").json()["instrument"]
    assert inst["sector"] == "Nifty Bank" and inst["sector_index"] == "Nifty Bank"
    lt = client.post("/api/lookthrough", json={"items": [{"scheme": sk, "amount": 100000}]}).json()
    assert sum(lt["sector_mix"].values()) == pytest.approx(sum(lt["mix"].values()), abs=1e-3)
    assert lt["sector_mix"]["Nifty Bank"] == pytest.approx(sum(h["pct"] for h in lt["holdings"] if h.get("sector") == "Nifty Bank" and h["category"] == "Equity"), abs=1e-3)
