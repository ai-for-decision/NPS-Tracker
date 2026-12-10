"""Fund scorecard: the pure rules, a small hand-calculated database, the overlay scenes and the NAV catch-up."""

from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from nps import config
from nps.api.app import create_app
from nps.compute import scorecard as s
from nps.db import DB
from nps.jobs import mf as mfjob
from nps.overlay import scenes
from nps.sources import mf

RULES = s.load_config()["rules"]
SEP, OCT, NOV = date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)


# ---------------------------------------------------------------- pure rules
def test_percentile_is_share_of_the_others_beaten():
    v = {"a": 1.0, "b": 2.0, "c": 3.0, "d": 4.0, "e": 5.0}
    assert s.percentile(v) == {"a": 0, "b": 25, "c": 50, "d": 75, "e": 100}
    assert s.percentile(v, higher_is_better=False)["a"] == 100
    assert s.percentile({**v, "e": 4.0})["d"] == pytest.approx(87.5)  # a tie counts half
    assert s.percentile({"a": 1.0, "b": 2.0}) == {}  # too few funds: no score


@pytest.mark.parametrize("side,excess,want", [(1, 5, "right"), (1, -5, "wrong"), (-1, -5, "right"), (-1, 5, "wrong"), (1, 0.5, "close"), (-1, -0.9, "close")])
def test_verdict(side, excess, want):
    assert s.verdict(side, excess, 1.0) == want


@pytest.mark.parametrize("side,prices,tag", [
    (1, [100, 110, 120, 130], "chased"),              # +30% in 3 months
    (1, [100, 100, 95, 80], "falling knife"),         # -16% this month, 20% under its high
    (1, [100, 102, 104, 108], "with the trend"),
    (1, [100, 100, 100, 97], "on weakness"),
    (-1, [100, 110, 115, 125], "sold into strength"),
    (-1, [150, 120, 110, 100], "sold late"),          # a third under its high
    (-1, [100, 100, 100, 95], "cut a loser"),
    (-1, [100, 100, 100, 105], "sold a riser"),
])
def test_chart_tags(side, prices, tag):
    assert s.chart_tag(side, prices, RULES)[0] == tag


def test_chart_tag_needs_four_months():
    assert s.chart_tag(1, [100, 110, 120], RULES) is None


def test_overall_reweights_missing_scores_and_refuses_when_too_few():
    w = {"a": 50, "b": 30, "c": 20}
    assert s.overall({"a": 80, "b": 40, "c": 60}, w, 60) == pytest.approx(64)
    assert s.overall({"a": 80, "b": 40, "c": None}, w, 60) == pytest.approx((80 * 50 + 40 * 30) / 80)
    assert s.overall({"a": 80, "b": None, "c": None}, w, 60) is None


def test_every_category_weight_override_is_a_real_score():
    cfg = s.load_config()
    for o in cfg["weights_by_category"].values():
        assert set(o) <= set(s.PILLARS)


@pytest.mark.parametrize("kind,name,want", [
    ("mf_unit", "Nippon India Silver ETF", "Gold & silver"), ("derivative", "GOLD .995 ETCD 04 Dec 2026 (long)", "Gold & silver"),
    ("foreign_equity", "Silver", "Gold & silver"), ("equity", "Sky Gold and Diamonds Ltd", "Indian equity"), ("derivative", "NIFTY Nov26 (long)", "Indian equity"),
    ("mf_unit", "SBI Overnight Fund", None), ("mf_unit", "Nifty 5 yr Benchmark G-Sec ETF", "Bonds"), ("treps_repo", "TREPS", None)])
def test_sleeve(kind, name, want):
    assert s.sleeve(kind, name) == want


# ---------------------------------------------------------------- a small market worked out by hand
# Five funds, each 100 of value: 60 in WIN + LOSE, 40 cash. In November WIN goes 100 -> 120, LOSE 100 -> 80.
# During October fund 0 moved everything from LOSE to WIN (right twice), fund 1 the other way (wrong twice); 2-4 sat still.
def days(a: date, b: date):
    while a <= b:
        if a.weekday() < 5:
            yield a
        a += timedelta(days=1)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    db = DB(f"sqlite:///{tmp_path / 't.db'}")
    t = db.t
    price = {SEP: {"WIN": 100, "LOSE": 100}, OCT: {"WIN": 100, "LOSE": 100}, NOV: {"WIN": 120, "LOSE": 80}}
    units = {SEP: [(30, 30)] * 5, OCT: [(60, 0), (0, 60), (30, 30), (30, 30), (30, 30)], NOV: [(60, 0), (0, 60), (30, 30), (30, 30), (30, 30)]}
    with db.engine.begin() as c:
        c.execute(t.raw_file.insert().values(id=1, sha256="x", source="t", path="x", bytes=1, first_url="x"))
        for iid, n in ((1, "WIN"), (2, "LOSE")):
            c.execute(t.instrument.insert().values(instrument_id=iid, asset_type="equity", name=n, isin=f"INE00000000{iid}"))
        c.execute(t.instrument.insert().values(instrument_id=3, asset_type="treps_repo", name="TREPS"))
        c.execute(t.instrument.insert().values(instrument_id=4, asset_type="mf_unit", name="Any Liquid Fund"))
        for k in range(5):
            key = f"MFT{k}:Fund"
            c.execute(t.pension_fund.insert().values(pfm_id=f"MFT{k}", name=f"T{k}", short_name=f"T{k}"))
            c.execute(t.scheme.insert().values(scheme_key=key, pfm_id=f"MFT{k}", family="Fund", category="Multi", display_name=f"T{k} Multi Asset Fund"))
            c.execute(t.variant.insert().values(code=f"MF{k}", scheme_key=key, plan="DIRECT", published_name="x"))
            nav = 100.0
            for i, d in enumerate(days(date(2026, 7, 30), date(2026, 11, 30))):
                move = (0.01, -0.01, 0.0)[i % 3]
                # fund 0 falls half as much as the rest; fund 4 gains a little on the quiet days
                nav *= 1 + (move / 2 if k == 0 and move < 0 else move) + (0.0005 if k == 4 and move == 0 else 0)
                c.execute(t.nav_daily.insert().values(code=f"MF{k}", nav_date=d, nav_e6=round(nav * 1e6), raw_file_id=1))
            for n, m in enumerate((SEP, OCT, NOV)):
                fid = k * 10 + n + 1
                end = s.month_end(m)
                a, b = units[m][k]
                val = {1: a * price[m]["WIN"], 2: b * price[m]["LOSE"], 4: 100, 3: 3900}
                aum = sum(val.values())
                c.execute(t.portfolio_file.insert().values(id=fid, raw_file_id=1, pf="t", scheme_key=key, sheet=str(fid), month=m, as_of=end, parser="t", status="loaded"))
                c.execute(t.scheme_month.insert().values(scheme_key=key, month=m, as_of=end, aum_paise=aum * 100, portfolio_file_id=fid))
                for iid, q in ((1, a), (2, b), (4, 1), (3, None)):
                    if val[iid]:
                        c.execute(t.holding.insert().values(scheme_key=key, month=m, instrument_id=iid, leg="long", quantity_e3=None if q is None else q * 1000,
                                                            market_value_paise=val[iid] * 100, source_file_id=fid, source_row=iid, raw_name="x"))
    return db


@pytest.fixture
def rep(db):
    cfg = s.load_config()
    cfg["rules"]["min_calls"] = 2  # the example only has two trades
    return s.report(db, "Multi", NOV, cfg)


def fund(rep, k):
    return next(f for f in rep["funds"] if f["key"] == f"MFT{k}:Fund")


def test_calls_are_last_months_trades_judged_by_this_months_prices(rep):
    good, bad = fund(rep, 0), fund(rep, 1)
    assert {(c["name"], c["side"], c["verdict"]) for c in good["calls"]} == {("WIN", 1, "right"), ("LOSE", -1, "right")}
    assert {(c["name"], c["side"], c["verdict"]) for c in bad["calls"]} == {("WIN", -1, "wrong"), ("LOSE", 1, "wrong")}
    assert good["pillars"]["stock_calls"]["score"] == 100 and bad["pillars"]["stock_calls"]["score"] == 0
    win = next(c for c in good["calls"] if c["name"] == "WIN")
    assert win["ret"] == pytest.approx(20) and rep["yardstick"] == pytest.approx(0, abs=0.01)  # WIN +20 and LOSE -20 held equally
    assert win["w_prev"] == pytest.approx(30) and win["w"] == pytest.approx(60)
    assert fund(rep, 2)["calls"] == [] and fund(rep, 2)["pillars"]["stock_calls"]["score"] is None
    assert "0 gradeable trades" in fund(rep, 2)["pillars"]["stock_calls"]["why"]


def test_defence_and_sideways_by_hand(rep):
    f0, f4 = fund(rep, 0), fund(rep, 4)
    # on down days fund 0 falls 0.5%, the other four 1%: category 0.9%, so capture = 0.5 / 0.9
    assert f0["pillars"]["defence"]["value"] == pytest.approx(100 * 0.5 / 0.9, abs=0.1)
    assert f0["pillars"]["defence"]["score"] == 100
    assert f4["pillars"]["sideways"]["score"] == 100
    assert f4["pillars"]["sideways"]["value"] == pytest.approx(5 - 1, abs=0.1)  # 5 bps against a category average of 1


def test_not_enough_months_is_none_with_a_reason_never_a_guess(db):
    r = s.report(db, "Multi", date(2026, 12, 1))  # December has no NAVs or portfolios
    assert all(f["overall"] is None and f["rank"] is None for f in r["funds"])
    assert all(x["score"] is None and x["why"] for f in r["funds"] for x in f["pillars"].values())


def test_a_split_is_not_a_crash(db):
    with db.engine.begin() as c:  # WIN splits 1:5 in November
        c.execute(db.t.holding.update().where(db.t.holding.c.instrument_id == 1, db.t.holding.c.month == NOV).values(
            quantity_e3=db.t.holding.c.quantity_e3 * 5))
    r = s.report(db, "Multi", NOV)
    assert not any(c["name"] == "WIN" for f in r["funds"] for c in f["calls"])
    assert any(u["name"] == "WIN" and "split" in u["why"] for u in r["ungraded"])


# ---------------------------------------------------------------- the screen
@pytest.mark.parametrize("raw,want", [
    ("ZYDUS LIFESCIENCE LTD ( EARLIER CADILLA)", "Zydus Lifescience"), ("SBI SMALL CAP FUND", "SBI Small Cap Fund"), ("ITC LTD", "ITC"),
    ("HDFC BANK LIMITED", "HDFC Bank"), ("VEDANTA IRON AND STEEL LIMITED FV 1", "Vedanta Iron and Steel"), ("Ola Electric Mobility Ltd **", "Ola Electric Mobility")])
def test_names_are_readable(raw, want):
    assert scenes.tidy(raw) == want


def test_overlay_flow(db, monkeypatch):
    cfg = s.load_config()
    cfg["rules"]["min_calls"] = 2
    cfg["mmr_groups"] = {"multi1": "T0 Multi Asset Fund", "multi9": "Not In Tracker Fund"}
    monkeypatch.setattr(s, "load_config", lambda: cfg)
    client = TestClient(create_app(lambda: db))
    assert client.get("/api/overlay").json()["scene"] == {"kind": "hide"}
    assert client.get("/api/scores/options").json() == [{"category": "Multi", "label": "Multi asset", "months": ["2026-11-01", "2026-10-01"]}]

    key = lambda k, g="multi1": client.post("/api/overlay/key", json={"key": k, "group": g})
    card = key("next").json()["scene"]
    assert card["kind"] == "card" and card["title"] == "T0 Multi Asset" and len(card["bars"]) == len(s.PILLARS)
    first, second = key("next").json()["scene"], key("next").json()["scene"]
    assert [first["kind"], second["kind"], first["index"], second["index"]] == ["call", "call", 1, 2]
    assert first["stamp"] == "RIGHT CALL" and first["foot"] == cfg["disclaimer"]
    assert key("next").json()["scene"]["index"] == 1  # wraps round
    v = client.get("/api/overlay").json()["version"]
    assert key("hide").json()["scene"] == {"kind": "hide"}
    assert client.get("/api/overlay").json()["version"] == v + 1
    assert key("card", "multi9").status_code == 404 and "mmr_groups" in key("card", "multi9").json()["detail"]
    assert client.post("/api/overlay", json={"scene": "call", "category": "Multi", "fund": "MFT2:Fund"}).status_code == 404  # no calls to show
    assert "<script>" in client.get("/overlay").text


# ---------------------------------------------------------------- NAV catch-up after missed days
def test_missed_days_are_filled_from_history(db, monkeypatch):
    ref = mf.SchemeRef(mf.BY_KEY["mf_dsp"], "T0 Multi Asset Fund", "Fund", "Multi", "0")
    monkeypatch.setattr(mf, "amfi_latest_navs", lambda text: {"0": (date(2026, 12, 9), Decimal("123.45"))})
    calls = []

    class Client:
        def get(self, url):
            calls.append(url)
            return httpx.Response(200, json={"data": [{"date": "09-12-2026", "nav": "123.45"}, {"date": "03-12-2026", "nav": "120.00"}]}, request=httpx.Request("GET", url))

    out = mfjob.load_navs(db, Client(), "", 1, [ref])
    assert out["errors"] == [] and out["mf_nav_rows"] == 2 and len(calls) == 1
    with db.engine.connect() as c:
        assert c.execute(sa.select(db.t.nav_daily.c.nav_e6).where(db.t.nav_daily.c.code == "MF0", db.t.nav_daily.c.nav_date == date(2026, 12, 3))).scalar() == 120_000_000
    mfjob.load_navs(db, Client(), "", 1, [ref])
    assert len(calls) == 1  # up to date: no second download
