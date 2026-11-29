"""Sharing the database through the repo's `data` branch: export cleans and compresses, the snapshot commit
has no parent, pull checks the checksum before replacing anything."""

import gzip
import hashlib
import json
import sqlite3
import subprocess

import httpx
import pytest

from nps import config, datashare


@pytest.fixture
def db(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    path = data / "nps.db"
    con = sqlite3.connect(path)
    con.executescript("""
        create table app_user (id integer primary key, name text);
        insert into app_user values (1, 'local');
        create table saved_screen (id integer primary key, user_id int, name text);
        insert into saved_screen values (1, 1, 'Tracker rules');
        create table portfolio (id integer primary key, user_id int, input_json text);
        insert into portfolio values (1, 1, '{"amounts": [100000]}');
        create table watchlist (id integer primary key);
        create table watchlist_item (id integer primary key);
        create table alert_subscription (id integer primary key);
        create table scheme_month (scheme_key text, month text);
        insert into scheme_month values ('A', '2026-09-01'), ('A', '2026-10-01'), ('B', '2026-10-01');
        create table mart_variant_return (as_of text);
        insert into mart_variant_return values ('2026-11-23');
    """)
    con.commit()
    con.close()
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "DATABASE_URL", f"sqlite:///{path}")
    return path


def _open_gz(path, tmp_path):
    out = tmp_path / "check.db"
    out.write_bytes(gzip.decompress(path.read_bytes()))
    return sqlite3.connect(out)


def test_export_empties_personal_tables_and_writes_manifest(db, tmp_path):
    m = datashare.export(tmp_path / "share")
    gz = tmp_path / "share" / "nps.db.gz"
    assert m["sha256"] == hashlib.sha256(gz.read_bytes()).hexdigest() and m["bytes"] == gz.stat().st_size
    assert m["data_as_of"] == "2026-11-23" and m["months"] == ["2026-09-01", "2026-10-01"] and m["schemes_with_holdings"] == 2
    con = _open_gz(gz, tmp_path)
    for t in datashare.PERSONAL_TABLES:
        assert con.execute(f"select count(*) from {t}").fetchone()[0] == 0
    assert con.execute("select name from app_user").fetchall() == [("local",)]  # the app still works
    assert con.execute("select count(*) from scheme_month").fetchone()[0] == 3
    assert json.loads((tmp_path / "share" / "manifest.json").read_text()) == m
    # The original database is untouched.
    assert sqlite3.connect(db).execute("select count(*) from portfolio").fetchone()[0] == 1


def test_export_is_byte_identical_for_the_same_data(db, tmp_path):
    a = datashare.export(tmp_path / "a")["sha256"]
    b = datashare.export(tmp_path / "b")["sha256"]
    assert a == b  # gzip without a timestamp: an unchanged database publishes an unchanged file


def test_snapshot_commit_has_no_parent_and_only_the_snapshot_files(db, tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    m = datashare.export(tmp_path / "share")
    commit = datashare.commit_snapshot(tmp_path / "share", m, cwd=repo)
    show = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True).stdout
    assert show("rev-list", "--parents", "-n", "1", commit).split() == [commit]
    assert sorted(show("ls-tree", "--name-only", commit).split()) == ["README.md", "manifest.json", "nps.db.gz"]
    assert "data as of 2026-11-23" in show("log", "-1", "--format=%s", commit)


def test_default_url_from_github_remote(monkeypatch):
    monkeypatch.delenv("NPS_DATA_URL", raising=False)
    for remote in ("git@github.com:ai-for-decision/NPS-Tracker.git", "https://github.com/ai-for-decision/NPS-Tracker",
                   "https://github.com/ai-for-decision/NPS-Tracker.git"):
        monkeypatch.setattr(datashare, "_git", lambda *a, remote=remote, **k: remote)
        assert datashare.default_url() == "https://raw.githubusercontent.com/ai-for-decision/NPS-Tracker/data"
    monkeypatch.setenv("NPS_DATA_URL", "https://example.test/snap/")
    assert datashare.default_url() == "https://example.test/snap"


def _server(files: dict[str, bytes], calls: list):
    def handler(req: httpx.Request):
        calls.append(req.url.path)
        name = req.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, content=files[name]) if name in files else httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_pull_installs_then_skips_when_current_and_keeps_a_backup(db, tmp_path):
    m = datashare.export(tmp_path / "share")
    files = {"manifest.json": json.dumps(m).encode(), "nps.db.gz": (tmp_path / "share" / "nps.db.gz").read_bytes()}
    calls = []
    sqlite3.connect(db).execute("create table local_only (x int)").connection.commit()
    with pytest.raises(RuntimeError, match="original"):  # never replaces a database that wasn't downloaded
        datashare.pull("https://x.test/data", client=_server(files, calls))
    r = datashare.pull("https://x.test/data", force=True, client=_server(files, calls))
    assert r["updated"] is True and calls[-1].endswith("/nps.db.gz")
    con = sqlite3.connect(db)
    assert con.execute("select count(*) from portfolio").fetchone()[0] == 0  # the shared copy, not the old one
    bak = sqlite3.connect(db.with_name("nps.db.bak-before-pull"))
    assert bak.execute("select count(*) from sqlite_master where name='local_only'").fetchone()[0] == 1
    calls.clear()
    assert datashare.pull("https://x.test/data", client=_server(files, calls))["updated"] is False
    assert calls == ["/data/manifest.json"]  # no download when already current


def test_pull_refuses_a_bad_checksum_and_changes_nothing(db, tmp_path):
    m = datashare.export(tmp_path / "share")
    files = {"manifest.json": json.dumps({**m, "sha256": "0" * 64}).encode(),
             "nps.db.gz": (tmp_path / "share" / "nps.db.gz").read_bytes()}
    before = db.read_bytes()
    with pytest.raises(RuntimeError, match="checksum"):
        datashare.pull("https://x.test/data", force=True, client=_server(files, []))
    assert db.read_bytes() == before


def test_pull_says_when_nothing_is_published(db):
    with pytest.raises(RuntimeError, match="No data snapshot published yet"):
        datashare.pull("https://x.test/data", client=_server({}, []))


def test_pull_into_an_empty_folder_needs_no_force(db, tmp_path):
    m = datashare.export(tmp_path / "share")
    files = {"manifest.json": json.dumps(m).encode(), "nps.db.gz": (tmp_path / "share" / "nps.db.gz").read_bytes()}
    db.unlink()
    assert datashare.pull("https://x.test/data", client=_server(files, []))["updated"] is True
    assert (config.DATA_DIR / ".data_version").read_text().strip() == m["sha256"]
