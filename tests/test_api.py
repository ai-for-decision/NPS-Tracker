from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from nps import config, raw_store
from nps.api.app import create_app
from nps.compute import returns
from nps.db import DB
from nps.jobs import nav as navjob

G = Path(__file__).parent / "golden" / "npst_nav" / "2026-11"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    db = DB(f"sqlite:///{tmp_path / 't.db'}")
    for f, url, code in [(G / "history_SM001025_all.xls", "https://x/h?navsubdataxls=SM001025", "SM001025"),
                         (G / "daily_2026-11-20.xls", "https://x/nav-report-excel", None)]:
        s = raw_store.store(db, "npst_nav", httpx.Response(200, content=f.read_bytes(), request=httpx.Request("GET", url)))
        navjob.load(db, s, code)
    returns.recompute(db)
    return TestClient(create_app(lambda: db))


def test_screener_returns_numbers_from_mart(client):
    data = client.get("/api/screener").json()
    assert data["as_of"] == "2026-11-20"
    rows = {r["code"]: r for r in data["rows"]}
    assert len(rows) == 263
    pop = rows["SM001003"]
    # 1Y: 58.9768 / 58.5391 - 1 = 0.7477% (absolute)
    assert pop["returns"]["1Y"]["ret"] == pytest.approx(0.7477, abs=1e-4)
    assert pop["returns"]["1Y"]["start_date"] == "2025-11-20"
    # 3Y CAGR on actual days: (58.9768 / 44.7959)^(365/1096) - 1
    assert pop["returns"]["3Y"]["ret"] == pytest.approx(((58.9768 / 44.7959) ** (365 / 1096) - 1) * 100, abs=1e-4)
    # POP code has no history from April to 19 Nov 2026 -> 1M not available, not estimated
    assert pop["returns"]["1M"]["ret"] is None
    direct = rows["SM001025"]
    assert direct["link"] == {"predecessor": "SM001003", "date": "2026-04-01"}
    assert direct["returns"]["1Y"]["uses_link"] is True
    assert direct["returns"]["1M"]["uses_link"] is False


def test_saved_screens_are_user_scoped(client):
    r = client.post("/api/screens", json={"name": "Equity T1", "rule": {"ac": ["E"]}})
    assert r.status_code == 200
    assert client.get("/api/screens").json() == [{"id": r.json()["id"], "name": "Equity T1", "rule": {"ac": ["E"]}}]
    assert client.delete(f"/api/screens/{r.json()['id']}").status_code == 200
    assert client.get("/api/screens").json() == []


def test_meta(client):
    m = client.get("/api/meta").json()
    assert m["data_as_of"] == "2026-11-20" and m["open_quarantine"] == 0 and m["nav_conflicts"] == 0
