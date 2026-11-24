"""Second wave of AMCs (quant, Sundaram, PPFAS, HSBC, Bank of India, AlphaGrep) through the full load path, and the
inbox for AMCs we may not fetch. Real files as published (tests/golden/mf_scale), loaded into a temporary DB."""

import shutil
from datetime import date
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa

from nps import config, raw_store
from nps.db import DB
from nps.jobs import inbox
from nps.jobs.holdings import LoadSummary, load_parsed
from nps.jobs import mf as mfjob
from nps.parsers import mf_portfolio
from nps.sources import mf

G = Path(__file__).parent / "golden" / "mf_scale"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(inbox, "_stable", lambda p, wait=0: True)
    return DB(f"sqlite:///{tmp_path / 't.db'}")


def setup_fund(db: DB, key: str, name: str) -> mf.SchemeRef:
    a = mf.BY_KEY[key]
    r = mf.SchemeRef(a, name, mf.family_of(name, a.amfi_name), "Flexi", "0")
    with db.engine.begin() as c:
        if not c.execute(sa.select(db.t.pension_fund).where(db.t.pension_fund.c.pfm_id == a.manager_id)).first():
            c.execute(db.t.pension_fund.insert().values(pfm_id=a.manager_id, name=a.amfi_name, short_name=a.short))
        c.execute(db.t.scheme.insert().values(scheme_key=r.scheme_key, pfm_id=a.manager_id, family=r.family, asset_class="E",
                                              category="Flexi", display_name=name))
    return r


def load(db: DB, file: str, key: str, name: str):
    r = setup_fund(db, key, name)
    stored = raw_store.store(db, key, httpx.Response(200, content=(G / file).read_bytes(), request=httpx.Request("GET", f"https://x/{file}")))
    ps = mf_portfolio.parse(stored.content, r.pattern)
    s = LoadSummary()
    load_parsed(db, key, key, stored, r.scheme_key, r.family, ps, mf_portfolio.PARSER_VERSION, s)
    with db.engine.connect() as c:
        pf = c.execute(sa.select(db.t.portfolio_file).where(db.t.portfolio_file.c.scheme_key == r.scheme_key)).one()
        kinds = dict(c.execute(sa.select(db.t.instrument.c.asset_type, sa.func.count()).select_from(
            db.t.holding.join(db.t.instrument)).where(db.t.holding.c.scheme_key == r.scheme_key).group_by(db.t.instrument.c.asset_type)).all())
    return ps, pf, kinds


def test_quant_futures_with_the_underlying_isin_are_separate_legs(db):
    ps, pf, kinds = load(db, "quant_all_2026-10.xlsx", "mf_quant", "quant Flexi Cap Fund")
    assert pf.status == "loaded", pf.reason
    assert kinds.get("derivative", 0) >= 1 and kinds["equity"] > 20  # same ISIN, two instruments: the stock and its future
    assert ps.as_of == date(2026, 10, 30)  # 'AS ON 30 Oct 2026' style date


def test_ppfas_treps_deal_code_and_foreign_stocks(db):
    ps, pf, kinds = load(db, "ppfas_all_2026-10.xls", "mf_ppfas", "Parag Parikh Flexi Cap Fund")
    assert pf.status == "loaded", pf.reason
    assert kinds.get("treps_repo") == 1  # 'TRP_021126' under 'Reverse Repo / TREPS'
    assert kinds.get("foreign_equity", 0) >= 3  # Alphabet, Meta, Microsoft, Amazon ...


def test_hsbc_total_net_assets_is_the_grand_total(db):
    ps, pf, kinds = load(db, "hsbc_flexi_cap_2026-10.xlsx", "mf_hsbc", "HSBC Flexi Cap Fund")
    assert pf.status == "loaded", pf.reason
    assert ps.grand_total.label.lower().startswith("total net assets")
    assert ps.grand_total.market_value == pytest.approx(56107481000, rel=1e-9)  # 5,61,074.81 lakh


def test_boi_two_repo_lines_add_up(db):
    ps, pf, kinds = load(db, "boi_all_2026-10.xlsx", "mf_boi", "Bank of India Small Cap Fund")
    assert pf.status == "loaded", pf.reason
    assert "both cash lines" in (pf.reason or "") or kinds.get("treps_repo") == 1


def test_alphagrep_gross_total_is_not_a_holding(db):
    ps, pf, kinds = load(db, "alphagrep_2026-10.xls", "mf_alphagrep", "AlphaGrep Multi Asset Allocation Fund")
    assert not any("gross total" in p.raw_name.lower() for p in ps.positions)
    assert {p.kind for p in ps.positions if "repo" in p.raw_name.lower() or "margin amount" in p.raw_name.lower()} <= {"treps", "cash"}
    assert pf.status == "loaded", pf.reason


def test_sundaram_july_date_without_a_space(db):
    ps, pf, kinds = load(db, "sundaram_equity_2026-07.xlsx", "mf_sundaram", "Sundaram Flexi Cap Fund")
    assert ps.as_of == date(2026, 7, 31) and pf.status == "loaded", pf.reason


# ---------------------------------------------------------------- inbox
def test_inbox_only_amcs_are_never_fetched_but_known():
    inbox_only = [a for a in mf.ADAPTERS if a.mode == "inbox"]
    assert {a.short for a in inbox_only} == {"Axis", "Kotak", "Canara Robeco", "ICICI Prudential", "Bandhan", "Bajaj Finserv", "Trust"}
    assert all(a.notes for a in inbox_only)  # the reason is recorded


def test_mutual_fund_file_dropped_in_the_inbox_is_recognised_and_loaded(db, tmp_path):
    setup_fund(db, "mf_union", "Union Small Cap Fund")
    setup_fund(db, "mf_axis", "Axis Small Cap Fund")  # an inbox-only AMC: known, so its files would be matched too
    assert {k for _, k, _, _ in mfjob.known_schemes(db)} == {"MFUNION:Small Cap Fund", "MFAXIS:Small Cap Fund"}
    box = tmp_path / "NPS Inbox"
    box.mkdir()
    shutil.copy(G / "union_small_cap_2026-10.xlsx", box / "downloaded.xlsx")
    r = inbox.ingest(db, box)
    assert r.attention == [] and len(r.loaded) == 1
    with db.engine.connect() as c:
        assert c.execute(sa.select(db.t.scheme_month.c.scheme_key)).scalar_one() == "MFUNION:Small Cap Fund"
