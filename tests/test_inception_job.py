from datetime import date
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa

from nps import config, raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.jobs import inception
from nps.jobs import nav as navjob

from tests.test_npst_returns import INCEPTION

G = Path(__file__).parent / "golden" / "npst_nav" / "2026-11"

PAGE = """<html><body>Returns as on 20th November, 2026.
<select id="edit-category-wrapper-scheme-category-data"><option value="">Select</option>
<option value="882">SCHEME E - TIER I GS</option></select></body></html>"""


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    d = DB(f"sqlite:///{tmp_path / 't.db'}")
    s = raw_store.store(d, "npst_nav", httpx.Response(200, content=(G / "daily_2026-11-20.xls").read_bytes(),
                                                       request=httpx.Request("GET", "https://x/nav-report-excel")))
    navjob.load(d, s)
    with d.engine.begin() as c:  # give SBI's GS code its NPS Trust label, as refresh_variants would
        c.execute(d.t.variant.update().where(d.t.variant.c.code == "SM001022").values(short_label="SCHEME E - TIER I GS"))
        c.execute(d.t.pension_fund.update().where(d.t.pension_fund.c.pfm_id == "PFM001").values(short_name="SBI"))
    return d


def test_refresh_stores_inception_for_matched_variant(db):
    def handler(req: httpx.Request):
        if "weekly-graphs-details" in str(req.url):
            return httpx.Response(200, text=INCEPTION)
        if req.url.path.endswith("robots.txt"):
            return httpx.Response(404)
        return httpx.Response(200, text=PAGE)

    client = PoliteClient(min_interval=0, transport=httpx.MockTransport(handler))
    out = inception.refresh(db, client)
    assert out["inception_dates"] == 1 and out["errors"] == []
    with db.engine.connect() as c:
        row = c.execute(sa.select(db.t.variant_inception)).one()
    assert row.code == "SM001022" and row.inception_date == date(2009, 5, 15)
    assert not inception.stale(db)
