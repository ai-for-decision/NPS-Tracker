"""Golden tests for the NPS Trust NAV parser and loader, built from real downloaded files."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa

from nps import config, raw_store
from nps.db import DB
from nps.jobs import nav as navjob
from nps.normalise.variants import classify
from nps.parsers import npst_nav

G = Path(__file__).parent / "golden" / "npst_nav" / "2026-11"
DAILY = G / "daily_2026-11-20.xls"
HIST = G / "history_SM001025_all.xls"


def test_daily_layout_and_values():
    layout, rows = npst_nav.parse(DAILY.read_bytes())
    assert layout == "daily"
    assert len(rows) == 263
    assert {r.nav_date for r in rows} == {date(2026, 11, 20)}
    by = {r.code: r for r in rows}
    assert by["SM001003"].nav == Decimal("58.9768")
    assert by["SM001022"].nav == Decimal("59.1317")
    assert by["SM001025"].nav_e6 == 59_101_000
    assert by["SM001003"].pfm_id == "PFM001"
    assert len({r.pfm_id for r in rows}) == 10


def test_history_layout_and_values():
    layout, rows = npst_nav.parse(HIST.read_bytes())
    assert layout == "history"
    assert len(rows) == 4300
    codes = {r.code for r in rows}
    assert codes == {"SM001003", "SM001025"}
    by = {(r.code, r.nav_date): r.nav for r in rows}
    assert by[("SM001003", date(2025, 11, 20))] == Decimal("58.5391")
    assert by[("SM001003", date(2023, 11, 20))] == Decimal("44.7959")
    assert by[("SM001003", date(2009, 5, 5))] == Decimal("10")
    assert by[("SM001025", date(2026, 4, 1))] == Decimal("51.6234")
    assert max(d for c, d in by if c == "SM001003") == date(2026, 3, 31)


@pytest.mark.parametrize("content,err", [
    (b"", npst_nav.LayoutUnknown),
    (b"ID\tDATE\tNAV\n1\t2026-01-01\t10\n", npst_nav.LayoutUnknown),
    (b"ID\tDATE OF NAV\tPFM NAME\tSCHEME ID\tSCHEME NAME\tNAV VALUE\n1\t2026-01-01\tX\tSM001003\tS\tabc\n", npst_nav.BadRow),
    (b"ID\tDATE OF NAV\tPFM NAME\tSCHEME ID\tSCHEME NAME\tNAV VALUE\n1\t01-01-2026\tX\tSM001003\tS\t10\n", npst_nav.BadRow),
    (b"ID\tDATE OF NAV\tPFM NAME\tSCHEME ID\tSCHEME NAME\tNAV VALUE\n1\t2026-01-01\tX\tXX1\tS\t10\n", npst_nav.BadRow),
    (b"ID\tDATE OF NAV\tPFM NAME\tSCHEME ID\tSCHEME NAME\tNAV VALUE\n1\t2026-01-01\tX\tSM001003\tS\n", npst_nav.BadRow),
])
def test_rejects_bad_files(content, err):
    with pytest.raises(err):
        npst_nav.parse(content)


@pytest.mark.parametrize("label,family,plan,ac,tier", [
    ("SCHEME E - TIER I POP", "SCHEME E - TIER I", "POP", "E", "I"),
    ("SCHEME E - TIER I GS", "SCHEME E - TIER I", "GS", "E", "I"),
    ("SCHEME C - TIER II DIRECT", "SCHEME C - TIER II", "DIRECT", "C", "II"),
    ("SCHEME NPS Lite - DIRECT", "SCHEME NPS Lite", "DIRECT", None, None),
    ("SCHEME -CG", "SCHEME -CG", "NA", None, None),
    ("NPS VATSALYA SCHEME - POP", "NPS VATSALYA SCHEME", "POP", None, None),
])
def test_classify(label, family, plan, ac, tier):
    c = classify(label, "whatever")
    assert (c.family, c.plan, c.asset_class, c.tier, c.classified) == (family, plan, ac, tier, True)


def test_unlabelled_variant_is_not_guessed():
    c = classify(None, "SBI PENSION FUND SCHEME A - TIER I")
    assert c.plan == "NA" and not c.classified


# ---------------------------------------------------------------- loader
@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    return DB(f"sqlite:///{tmp_path / 't.db'}")


def _resp(path: Path, url: str) -> httpx.Response:
    return httpx.Response(200, content=path.read_bytes(), request=httpx.Request("GET", url),
                          headers={"content-type": "application/vnd.ms-excel"})


def test_load_is_idempotent_and_records_link(db):
    hist_url = "https://npstrust.org.in/scheme-wise-nav-report-excel?navcatdataxls=PFM001&navyearselxls=all&navsubdataxls=SM001025"
    s1 = raw_store.store(db, "npst_nav", _resp(HIST, hist_url))
    r1 = navjob.load(db, s1, "SM001025")
    assert (r1.rows, r1.inserted, r1.conflicts, r1.links) == (4300, 4300, 0, 1)
    assert s1.path.exists() and s1.path.read_bytes() == HIST.read_bytes()

    s2 = raw_store.store(db, "npst_nav", _resp(HIST, hist_url))
    assert s2.raw_file_id == s1.raw_file_id and not s2.is_new
    r2 = navjob.load(db, s2, "SM001025")
    assert (r2.inserted, r2.conflicts, r2.links) == (0, 0, 0)

    sd = raw_store.store(db, "npst_nav", _resp(DAILY, "https://npstrust.org.in/nav-report-excel"))
    rd = navjob.load(db, sd)
    assert rd.inserted == 262  # SM001025 on 2026-11-20 was already in the history file
    with db.engine.connect() as c:
        link = c.execute(sa.select(db.t.variant_link)).one()
        assert (link.code, link.predecessor_code, link.link_date) == ("SM001025", "SM001003", date(2026, 4, 1))
        assert c.execute(sa.select(sa.func.count()).select_from(db.t.fetch_log)).scalar() == 3


def test_conflicting_value_is_recorded_not_overwritten(db):
    s = raw_store.store(db, "npst_nav", _resp(DAILY, "https://x/nav-report-excel"))
    navjob.load(db, s)
    changed = DAILY.read_bytes().replace(b"SM001003\tSBI PENSION FUND SCHEME E - TIER I\t58.9768",
                                         b"SM001003\tSBI PENSION FUND SCHEME E - TIER I\t58.9769")
    assert changed != DAILY.read_bytes()
    s2 = raw_store.store(db, "npst_nav", httpx.Response(200, content=changed, request=httpx.Request("GET", "https://x/nav-report-excel")))
    r = navjob.load(db, s2)
    assert r.conflicts == 1 and r.inserted == 0
    with db.engine.connect() as c:
        v = c.execute(sa.select(db.t.nav_daily.c.nav_e6).where(db.t.nav_daily.c.code == "SM001003")).scalar()
        assert v == 58_976_800
        assert c.execute(sa.select(sa.func.count()).select_from(db.t.nav_conflict)).scalar() == 1


def test_bad_file_is_quarantined(db):
    s = raw_store.store(db, "npst_nav", httpx.Response(200, content=b"<html>error</html>", request=httpx.Request("GET", "https://x/y")))
    r = navjob.load(db, s)
    assert r.quarantined and r.inserted == 0
    with db.engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(db.t.quarantine)).scalar() == 1
