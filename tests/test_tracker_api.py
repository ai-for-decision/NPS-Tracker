"""Tracker / analytics / moves API on real LIC files (Sep + Oct 2026) with hand-set NAVs."""

from datetime import date
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from nps import config, raw_store
from nps.api.app import create_app
from nps.api.holdings import category
from nps.compute import holding_change
from nps.db import DB
from nps.jobs.holdings import LoadSummary, load_file

G = Path(__file__).parent / "golden" / "lic"
SK = "PFM003:SCHEME E - TIER I"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    db = DB(f"sqlite:///{tmp_path / 't.db'}")
    raw = raw_store.store(db, "test", httpx.Response(200, content=b"nav", request=httpx.Request("GET", "https://x/nav")))
    with db.engine.begin() as c:
        c.execute(db.t.pension_fund.insert().values(pfm_id="PFM003", name="LIC Pension Fund Ltd.", short_name="LIC"))
        c.execute(db.t.scheme.insert().values(scheme_key=SK, pfm_id="PFM003", family="SCHEME E - TIER I", asset_class="E", tier="I"))
        c.execute(db.t.variant.insert().values(code="SM003005", scheme_key=SK, plan="POP", published_name="LIC E I", classified=True))
        # NAV 40 -> 42 between the two statement dates: fund return exactly +5%
        c.execute(db.t.nav_daily.insert(), [dict(code="SM003005", nav_date=date(2026, 9, 30), nav_e6=40_000_000, raw_file_id=raw.raw_file_id),
                                            dict(code="SM003005", nav_date=date(2026, 10, 30), nav_e6=42_000_000, raw_file_id=raw.raw_file_id)])
    s = LoadSummary()
    for m in ("2026-09", "2026-10"):
        body = (G / m / "source.xlsx").read_bytes()
        load_file(db, "lic", raw_store.store(db, "pf_lic", httpx.Response(200, content=body, request=httpx.Request("GET", f"https://x/{m}"))),
                  "SCHEME E - TIER I", s)
    assert len(s.loaded) == 2
    holding_change.recompute(db)
    return TestClient(create_app(lambda: db))


def test_month_stats(client):
    t = client.get("/api/tracker", params={"scheme": SK, "months": 2}).json()
    oct_, sep = t["month_stats"]["2026-10-01"], t["month_stats"]["2026-09-01"]
    assert oct_["aum"] == 75847118849.11 and oct_["aum_prev"] == 74177518174.96
    assert oct_["aum_change_pct"] == pytest.approx((75847118849.11 / 74177518174.96 - 1) * 100, abs=1e-4)
    assert oct_["nav_return_pct"] == pytest.approx(5.0)
    flows = [r["change"]["flow"] for r in t["rows"] if r["change"] and r["change"]["flow"] is not None]
    assert oct_["buys"] == pytest.approx(sum(f for f in flows if f > 0)) and oct_["buys"] > 0
    assert oct_["sells"] == pytest.approx(sum(f for f in flows if f < 0)) and oct_["sells"] < 0
    assert sep["aum_prev"] is None and sep["nav_return_pct"] is None  # August not loaded here: shown as unknown, not zero


def test_categories_and_dated_weights(client):
    t = client.get("/api/tracker", params={"scheme": SK, "months": 2}).json()
    groups = {r["group"] for r in t["rows"]}
    assert {"Equity", "Liquid & overnight funds", "Cash, TREPS & NCA"} <= groups
    assert t["group_order"][0] == "Equity"
    icici = next(r for r in t["rows"] if r["isin"] == "INE090A01021")
    assert [x["month"] for x in icici["spark"]] == ["2026-09-01", "2026-10-01"]
    assert icici["spark"][-1]["w"] == pytest.approx(7.130530, abs=1e-6)


@pytest.mark.parametrize("asset,name,cat", [
    ("equity", "HDFC Bank", "Equity"), ("preference", "6% TVS pref", "Equity"),
    ("reit_invit", "Embassy Office Parks REIT", "REIT / InvIT"),
    ("mf_unit", "NIPPON INDIA ETF GOLD BEES", "Gold & silver ETFs"), ("mf_unit", "Aditya Birla Sun Life Silver ETF", "Gold & silver ETFs"),
    ("mf_unit", "SBI Overnight Fund Direct Plan Growth", "Liquid & overnight funds"), ("mf_unit", "Kotak Liquid Direct", "Liquid & overnight funds"),
    ("mf_unit", "Money-market mutual fund units (not itemised)", "Liquid & overnight funds"),
    ("mf_unit", "DSP Mutual Fund - DSP Nifty 50 ETF", "Equity ETFs & funds"),
    ("treps_repo", "TREPS", "Cash, TREPS & NCA"), ("unclassified", "Lohia Corp", "Unclassified"),
])
def test_category_rules(asset, name, cat):
    assert category(asset, name) == cat


def test_analytics_mix_uses_categories_and_sums_to_100(client):
    a = client.get("/api/analytics").json()
    mix = a["schemes"][0]["cap_mix"]
    assert "Liquid & overnight funds" in mix and "MF / ETF units" not in mix
    assert sum(mix.values()) == pytest.approx(100, abs=0.01)


def test_moves_filters(client):
    m = client.get("/api/moves", params={"direction": "sells", "min_flow_cr": 1}).json()
    assert m["rows"] and all(r["flow"] <= -1e7 for r in m["rows"])
    b = client.get("/api/moves", params={"direction": "buys", "statuses": "ADD"}).json()
    assert b["rows"] and all(r["flow"] > 0 and r["status"] == "ADD" for r in b["rows"])
