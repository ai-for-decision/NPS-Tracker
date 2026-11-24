"""Inbox: files saved by hand are identified from their contents, gated, loaded and filed away."""

import shutil
from pathlib import Path

import pytest
import sqlalchemy as sa

from nps import config
from nps.db import DB
from nps.jobs import inbox

G = Path(__file__).parent / "golden"
KOTAK = G / "kotak" / "2026-10" / "source.xlsx"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(inbox, "_stable", lambda p, wait=0: True)
    d = DB(f"sqlite:///{tmp_path / 't.db'}")
    with d.engine.begin() as c:
        c.execute(d.t.pension_fund.insert().values(pfm_id="PFM005", name="Kotak Mahindra Pension Fund Ltd.", short_name="Kotak"))
        c.execute(d.t.scheme.insert().values(scheme_key="PFM005:SCHEME E - TIER I", pfm_id="PFM005",
                                             family="SCHEME E - TIER I", asset_class="E", tier="I"))
    box = tmp_path / "NPS Inbox"
    box.mkdir()
    return d, box


def test_identifies_kotak_from_contents_not_name():
    assert inbox.identify(KOTAK.read_bytes()) == ("pf", "kotak")


def test_kotak_file_is_loaded_and_moved(env):
    db, box = env
    shutil.copy(KOTAK, box / "whatever-name.xlsx")  # the file name doesn't matter
    r = inbox.ingest(db, box)
    assert r.loaded == ["kotak SCHEME E - TIER I 2026-10"] and r.attention == []
    assert not (box / "whatever-name.xlsx").exists() and len(list((box / "processed").iterdir())) == 1
    with db.engine.connect() as c:
        n, total = c.execute(sa.text("select count(*), sum(market_value_paise) from holding")).one()
        aum = c.execute(sa.text("select aum_paise from scheme_month")).scalar()
    assert n == 52 and total == aum == 4639891400899
    # the same file again is harmless
    shutil.copy(KOTAK, box / "again.xlsx")
    r = inbox.ingest(db, box)
    assert r.loaded == [] and r.attention == [] and len(r.already) == 1


def test_unknown_file_goes_to_needs_attention_with_a_note(env):
    db, box = env
    shutil.copy(G / "amfi" / "mcap_30jun2026.xlsx", box / "random.xlsx")
    (box / "partial.xlsx.crdownload").write_bytes(b"x")
    (box / "notes.pdf").write_bytes(b"%PDF")
    r = inbox.ingest(db, box)
    assert r.loaded == [] and len(r.attention) == 1
    moved = list((box / "needs-attention").iterdir())
    assert any(p.name.endswith(".txt") and "Could not tell which fund" in p.read_text() for p in moved)
    assert (box / "partial.xlsx.crdownload").exists() and (box / "notes.pdf").exists()  # untouched
