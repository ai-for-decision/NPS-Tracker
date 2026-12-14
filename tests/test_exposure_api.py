"""Company holders, look-through and saved portfolios, on real LIC (Sep + Oct 2026) and Aditya Birla (Oct 2026) files.

Aditya Birla has only October loaded here, so it also exercises the same-month rule (C7) and the
"previous month not loaded" status.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from nps import config, raw_store
from nps.api import app as app_module
from nps.api.app import create_app
from nps.compute import holding_change
from nps.compute.lookthrough import concentration, exposures
from nps.db import DB
from nps.jobs.holdings import LoadSummary, load_file

G = Path(__file__).parent / "golden"
LIC, AB = "PFM003:SCHEME E - TIER I", "PFM010:SCHEME E - TIER I"
HDFC_BANK = "INE040A01034"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    db = DB(f"sqlite:///{tmp_path / 't.db'}")
    with db.engine.begin() as c:
        for pfm, short in (("PFM003", "LIC"), ("PFM010", "Aditya Birla")):
            c.execute(db.t.pension_fund.insert().values(pfm_id=pfm, name=f"{short} Pension Fund", short_name=short))
            c.execute(db.t.scheme.insert().values(scheme_key=f"{pfm}:SCHEME E - TIER I", pfm_id=pfm, family="SCHEME E - TIER I",
                                                  asset_class="E", tier="I"))
    s = LoadSummary()
    for pf, m in (("lic", "2026-09"), ("lic", "2026-10"), ("aditya_birla", "2026-10")):
        body = (G / pf / m / "source.xlsx").read_bytes()
        raw = raw_store.store(db, f"pf_{pf}", httpx.Response(200, content=body, request=httpx.Request("GET", f"https://x/{pf}/{m}")))
        load_file(db, pf, raw, "SCHEME E - TIER I", s)
    assert len(s.loaded) == 3, s
    holding_change.recompute(db)
    return db, TestClient(create_app(lambda: db))


def _weight(db, scheme, month, isin) -> Decimal:
    """Independent check: value / AUM straight from the loaded holdings, not from the mart."""
    t = db.t
    with db.engine.connect() as c:
        aum = c.execute(sa.select(t.scheme_month.c.aum_paise).where(t.scheme_month.c.scheme_key == scheme,
                                                                     t.scheme_month.c.month == month)).scalar_one()
        v = c.execute(sa.select(sa.func.sum(t.holding.c.market_value_paise)).select_from(t.holding.join(t.instrument))
                      .where(t.holding.c.scheme_key == scheme, t.holding.c.month == month, t.instrument.c.isin == isin)).scalar_one()
    return Decimal(v) / Decimal(aum) * 100


def _hdfc_id(client) -> int:
    hits = client.get("/api/company/search", params={"q": "hdfc bank"}).json()
    hit = next(h for h in hits if h["isin"] == HDFC_BANK)
    return hit["instrument_id"]


# ---------------------------------------------------------------- pure functions
def test_exposures_is_amount_times_weight():
    e = exposures({"A": Decimal(600000), "B": Decimal(400000)}, {"A": {1: Decimal("10"), 2: Decimal("5")}, "B": {1: Decimal("2.5")}})
    assert e[1]["rupees"] == Decimal(70000) and e[1]["by_scheme"] == {"A": Decimal(60000), "B": Decimal(10000)}
    assert e[2]["rupees"] == Decimal(30000) and set(e[2]["by_scheme"]) == {"A"}


def test_concentration_top10_and_hhi():
    c = concentration([Decimal(x) for x in (50, 30, 20)])
    assert c == {"top10": Decimal(100), "hhi": Decimal(2500 + 900 + 400), "count": 3}


# ---------------------------------------------------------------- company page
def test_search_finds_company_and_mf_universe_is_separate(env):
    _, client = env
    hits = client.get("/api/company/search", params={"q": "hdfc bank"}).json()
    assert hits[0]["isin"] == HDFC_BANK and hits[0]["holders"] == 2
    assert client.get("/api/company/search", params={"q": "hdfc bank", "universe": "mf"}).json() == []
    default = client.get("/api/company/search").json()
    assert len(default) == 20 and default == sorted(default, key=lambda h: -h["value"])  # most-held first


def test_company_like_for_like_and_same_month_rule(env):
    db, client = env
    d = client.get(f"/api/company/{_hdfc_id(client)}", params={"months": 4}).json()
    assert d["months"] == ["2026-09-01", "2026-10-01"] and d["latest"] == "2026-10-01"
    assert d["common_schemes"] == [LIC]  # Aditya Birla has no September here
    assert d["totals"]["2026-09-01"]["schemes_loaded"] == 1 and d["totals"]["2026-10-01"]["schemes_loaded"] == 2
    lic = next(s for s in d["schemes"] if s["scheme"] == LIC)
    ab = next(s for s in d["schemes"] if s["scheme"] == AB)
    assert lic["in_every_month"] and not ab["in_every_month"]
    # like-for-like = LIC only; all-funds total in October = LIC + Aditya Birla
    for m in d["months"]:
        assert d["like_for_like"][m]["shares"] == lic["cells"][m]["q"]
    assert d["totals"]["2026-10-01"]["shares"] == pytest.approx(lic["cells"]["2026-10-01"]["q"] + ab["cells"]["2026-10-01"]["q"])
    # weight is value / AUM, checked against the raw holding rows
    assert lic["cells"]["2026-10-01"]["w"] == pytest.approx(float(_weight(db, LIC, "2026-10-01", HDFC_BANK)), abs=1e-4)
    # no previous month for Aditya Birla: never called NEW
    assert ab["cells"]["2026-10-01"]["status"] == "NA" and ab["cells"]["2026-10-01"]["flow"] is None


def test_unknown_company_is_404(env):
    _, client = env
    assert client.get("/api/company/99999999").status_code == 404


# ---------------------------------------------------------------- look-through
def test_lookthrough_matches_hand_calculation(env):
    db, client = env
    r = client.post("/api/lookthrough", json={"items": [{"scheme": LIC, "amount": 600000}, {"scheme": AB, "amount": "400000"}], "months": 6}).json()
    assert r["months"] == ["2026-10-01"]  # only month both are loaded (C7)
    assert r["total"] == 1_000_000
    hdfc = next(h for h in r["holdings"] if h["isin"] == HDFC_BANK)
    want = 600000 * _weight(db, LIC, "2026-10-01", HDFC_BANK) / 100 + 400000 * _weight(db, AB, "2026-10-01", HDFC_BANK) / 100
    assert hdfc["rupees"] == pytest.approx(float(want), abs=0.01)
    assert hdfc["pct"] == pytest.approx(float(want / 10000), abs=1e-4)
    assert sum(b["rupees"] for b in hdfc["by_scheme"]) == pytest.approx(hdfc["rupees"], abs=0.02)
    # every rupee is accounted for: each fund's weights sum to 100% within the load gate's 0.5%
    assert sum(h["pct"] for h in r["holdings"]) == pytest.approx(100, abs=0.5)
    assert sum(r["mix"].values()) == pytest.approx(sum(h["pct"] for h in r["holdings"]), abs=1e-3)
    assert r["holdings"] == sorted(r["holdings"], key=lambda h: -h["rupees"])


def test_lookthrough_overlap_equals_pairwise_overlap(env):
    _, client = env
    r = client.post("/api/lookthrough", json={"items": [{"scheme": LIC, "amount": 1}, {"scheme": AB, "amount": 1}]}).json()
    ov = client.get("/api/overlap", params={"a": LIC, "b": AB, "month": "2026-10-01"}).json()
    assert len(r["overlaps"]) == 1
    assert r["overlaps"][0]["overlap_w"] == pytest.approx(ov["overlap_w"], abs=0.01)


def test_lookthrough_history_holds_amounts_fixed(env):
    _, client = env
    r = client.post("/api/lookthrough", json={"items": [{"scheme": LIC, "amount": 100000}], "months": 6}).json()
    assert r["months"] == ["2026-09-01", "2026-10-01"]
    hdfc = next(h for h in r["holdings"] if h["isin"] == HDFC_BANK)
    lic = client.get(f"/api/company/{hdfc['instrument_id']}").json()
    cells = next(s for s in lic["schemes"] if s["scheme"] == LIC)["cells"]
    for h in hdfc["history"]:  # one scheme: % of you == the fund's own weight that month
        assert h["pct"] == pytest.approx(cells[h["month"]]["w"], abs=1e-3)


def test_unknown_fund_is_left_out_not_blocking(env):
    """One fund we can't look through no longer stops the X-ray: it is listed with the reason, the rest is computed."""
    _, client = env
    r = client.post("/api/lookthrough", json={"items": [{"scheme": LIC, "amount": 1}, {"scheme": "PFM999:NOPE", "amount": 1}]}).json()
    assert r["months"] == ["2026-09-01", "2026-10-01"]
    assert r["total"] == 1 and r["entered_total"] == 2 and r["covered_pct"] == 50
    assert [(x["key"], x["reason"]) for x in r["not_included"]] == [("PFM999:NOPE", "Not a scheme we know.")]


def _drop_month(db, scheme, month):
    with db.engine.begin() as c:
        c.execute(db.t.mart_holding_change.delete().where(db.t.mart_holding_change.c.scheme_key == scheme,
                                                         db.t.mart_holding_change.c.month == month))
        c.execute(db.t.scheme_month.delete().where(db.t.scheme_month.c.scheme_key == scheme, db.t.scheme_month.c.month == month))


@pytest.mark.parametrize("lic_amt,ab_amt,month,left", [(700, 300, "2026-09-01", AB), (300, 700, "2026-10-01", LIC)])
def test_month_covering_most_money_wins_and_others_are_named(env, lic_amt, ab_amt, month, left):
    """LIC only has September, Aditya Birla only October: months are never mixed, so the X-ray uses the month
    holding most of the money and names the other fund with its own month."""
    db, client = env
    _drop_month(db, LIC, date(2026, 10, 1))
    r = client.post("/api/lookthrough", json={"items": [{"scheme": LIC, "amount": lic_amt}, {"scheme": AB, "amount": ab_amt}]}).json()
    assert r["months"] == [month] and r["latest"] == month
    assert [x["key"] for x in r["not_included"]] == [left]
    assert "months are never mixed" in r["not_included"][0]["reason"]
    assert r["total"] == max(lic_amt, ab_amt) and r["entered_total"] == 1000


def test_direct_share_adds_to_the_same_company(env):
    db, client = env
    with db.engine.connect() as c:
        iid = c.execute(sa.select(db.t.instrument.c.instrument_id).where(db.t.instrument.c.isin == HDFC_BANK)).scalar()
    base = client.post("/api/lookthrough", json={"items": [{"scheme": LIC, "amount": 100000}]}).json()
    r = client.post("/api/lookthrough", json={"items": [{"asset": "nps", "key": LIC, "amount": 100000},
                                                       {"asset": "stock", "key": str(iid), "amount": 5000}]}).json()
    h0 = next(h for h in base["holdings"] if h["isin"] == HDFC_BANK)
    h1 = next(h for h in r["holdings"] if h["isin"] == HDFC_BANK)
    assert h1["rupees"] == pytest.approx(h0["rupees"] + 5000, abs=0.01)
    assert {b["pf"] for b in h1["by_scheme"]} == {"LIC", "Held directly"}
    assert r["total"] == 105000 and r["not_included"] == []
    assert sum(h["pct"] for h in r["holdings"]) == pytest.approx(100, abs=0.5)


def test_crypto_is_accepted_but_listed_not_estimated(env):
    _, client = env
    r = client.post("/api/lookthrough", json={"items": [{"asset": "nps", "key": LIC, "amount": 900},
                                                       {"asset": "crypto", "key": "BTC", "amount": 100}]}).json()
    assert r["total"] == 900 and r["entered_total"] == 1000 and r["covered_pct"] == 90
    (left,) = r["not_included"]
    assert left["asset"] == "crypto" and left["key"] == "BTC" and "crypto" in left["reason"].lower()
    assert not any("BTC" in h["name"] for h in r["holdings"])


def test_only_planned_assets_says_nothing_to_look_through(env):
    _, client = env
    r = client.post("/api/lookthrough", json={"items": [{"asset": "gold", "key": "SGB", "amount": 10}]}).json()
    assert r["months"] == [] and r["not_included"][0]["asset"] == "gold"


def test_asset_classes_listed(env):
    _, client = env
    got = {a["key"]: a["available"] for a in client.get("/api/assets").json()}
    assert got["nps"] and got["mf"] and got["stock"] and not got["crypto"]


@pytest.mark.parametrize("body", [{"items": []}, {"items": [{"scheme": LIC, "amount": 0}]}, {"items": [{"scheme": LIC, "amount": "abc"}]}])
def test_lookthrough_rejects_bad_input(env, body):
    _, client = env
    assert client.post("/api/lookthrough", json=body).status_code == 400


# ---------------------------------------------------------------- saved portfolios (user-owned)
def test_portfolios_crud_is_user_scoped(env):
    db, client = env
    items = [{"scheme": LIC, "amount": 600000}, {"scheme": AB, "amount": 400000.5}]
    pid = client.post("/api/portfolios", json={"name": "My NPS", "items": items}).json()["id"]
    assert client.post("/api/portfolios", json={"name": "My NPS", "items": items[:1]}).json()["id"] == pid  # same name updates
    got = client.get("/api/portfolios").json()
    assert got == [{"id": pid, "name": "My NPS", "items": [{"asset": "nps", "key": LIC, "amount": "600000"}]}]
    udb = client.app.state.user_db()
    with udb.engine.connect() as c:  # saved in the users database, not the market database
        assert c.execute(sa.select(udb.t.portfolio.c.user_id).where(udb.t.portfolio.c.id == pid)).scalar_one() == 1
    assert "portfolio" not in db.t._md.tables or not db.engine.connect().execute(sa.select(db.t.portfolio)).all()

    client.app.dependency_overrides[app_module.current_user] = lambda: 2  # someone else
    client.app.dependency_overrides[app_module.optional_user] = lambda: 2
    assert client.get("/api/portfolios").json() == []
    assert client.delete(f"/api/portfolios/{pid}").status_code == 404
    client.app.dependency_overrides.clear()

    assert client.delete(f"/api/portfolios/{pid}").json() == {"deleted": pid}
    assert client.get("/api/portfolios").json() == []


def test_portfolio_with_many_asset_classes_round_trips(env):
    _, client = env
    items = [{"asset": "mf", "key": "MFDSP:Flexi Cap Fund", "amount": "1000"}, {"asset": "stock", "key": "7", "amount": "2.50"},
             {"asset": "crypto", "key": "BTC", "amount": "300"}]
    client.post("/api/portfolios", json={"name": "Mixed", "items": items})
    assert client.get("/api/portfolios").json()[0]["items"] == [{**items[0]}, {**items[1], "amount": "2.5"}, items[2]]
    assert client.post("/api/portfolios", json={"name": "Bad", "items": [{"asset": "nft", "key": "x", "amount": 1}]}).status_code == 400


@pytest.mark.parametrize("body", [{"name": "", "items": [{"scheme": LIC, "amount": 1}]}, {"name": "x", "items": []},
                                  {"name": "x", "items": [{"scheme": LIC, "amount": -5}]}, {"name": "x", "items": [{"scheme": "", "amount": 5}]}])
def test_portfolio_validation(env, body):
    _, client = env
    assert client.post("/api/portfolios", json=body).status_code == 400


# ---------------------------------------------------------------- overlap: similar funds, pair shares
def test_similar_funds_ranked_and_consistent_with_pair_overlap(env):
    _, client = env
    r = client.get("/api/overlap/similar", params={"scheme": LIC}).json()
    assert r["month"] == "2026-10-01" and r["compared"] == 1 and r["rows"][0]["scheme"] == AB
    pair = client.get("/api/overlap", params={"a": LIC, "b": AB, "month": "2026-10-01"}).json()
    assert r["rows"][0]["overlap_w"] == pair["overlap_w"]
    # each fund's own weight in the shared names is at least the overlap (overlap takes the smaller weight)
    assert pair["a_common_w"] >= pair["overlap_w"] and pair["b_common_w"] >= pair["overlap_w"]
    assert pair["a_sec_w"] >= pair["a_common_w"]
    # September: only LIC is loaded, so nothing to compare with (never mixed with October)
    assert client.get("/api/overlap/similar", params={"scheme": LIC, "month": "2026-09-01"}).json()["rows"] == []
    assert client.get("/api/overlap/similar", params={"scheme": "PFM999:NOPE"}).status_code == 404


def test_analytics_without_pairs_and_across_universes(env):
    _, client = env
    a = client.get("/api/analytics", params={"universe": "all", "pairs": "false"}).json()
    assert a["matrix"] == [] and len(a["schemes"]) == 2
    b = client.get("/api/analytics", params={"universe": "all", "schemes": f"{LIC},{AB}"}).json()
    assert len(b["matrix"]) == 1


def test_stale_amc_is_reported(env):
    db, _ = env
    from nps.jobs import mf as mfjob
    assert mfjob.stale_amcs(db, {"PFM003", "PFM010"}) == []  # both have October
    with db.engine.begin() as c:
        c.execute(sa.delete(db.t.scheme_month).where(db.t.scheme_month.c.scheme_key == AB))
        c.execute(db.t.scheme_month.insert().values(scheme_key=AB, month=date(2026, 7, 1), as_of=date(2026, 7, 31), aum_paise=1,
                                                    portfolio_file_id=1))
    msg = mfjob.stale_amcs(db, {"PFM003", "PFM010"})
    assert len(msg) == 1 and msg[0].startswith("PFM010: newest portfolio is Jul 2026")


def test_pending_fund_houses_are_listed_with_reason_and_page(env):
    db, client = env
    with db.engine.begin() as c:
        c.execute(db.t.pension_fund.insert().values(pfm_id="MFAXIS", name="Axis Mutual Fund", short_name="Axis"))
        c.execute(db.t.scheme.insert().values(scheme_key="MFAXIS:Small Cap Fund", pfm_id="MFAXIS", family="Small Cap Fund",
                                              asset_class="E", category="Small", display_name="Axis Small Cap Fund"))
    d = client.get("/api/mf/pending").json()
    axis = next(h for h in d["houses"] if h["amc"] == "Axis")
    assert axis["waiting"] == 1 and axis["funds"][0]["name"] == "Axis Small Cap Fund"
    assert "robots.txt" in axis["why"] and axis["page"].startswith("https://www.axismf.com/")
    assert {h["amc"] for h in d["houses"]} == {"Axis", "Kotak", "Canara Robeco", "ICICI Prudential", "Bandhan", "Bajaj Finserv", "Trust"}
