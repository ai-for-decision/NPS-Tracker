import httpx

from nps import doctor
from nps.http import PoliteClient
from nps.sources.registry import Source

SRC = Source("x", "X", "https://x.example/page", "pf")


def resp(code, body=b"a" * 1000, url="https://x.example/page"):
    return httpx.Response(code, content=body, request=httpx.Request("GET", url), headers={"content-type": "text/html"})


def test_classify():
    assert doctor.classify(SRC, resp(200), None)[0] == doctor.OK
    assert doctor.classify(SRC, resp(200, b"tiny"), None)[0] == doctor.WARN
    assert doctor.classify(SRC, resp(200, url="https://other.example/p"), None)[0] == doctor.WARN
    assert doctor.classify(SRC, resp(200, url="https://www.x.example/page"), None)[0] == doctor.OK
    fp = b"<html><script>var Fingerprint=function(){};window.onload=function(){Fingerprint.start('/__verify/fp')}</script>" + b" " * 4000
    assert doctor.classify(SRC, resp(200, fp), None)[0] == doctor.FAIL
    status, detail = doctor.classify(SRC, resp(200, url="https://validate.perfdrive.com/?ssr=SECRETIP"), None)
    assert status == doctor.FAIL and "bot-protection" in detail and "SECRETIP" not in detail
    assert doctor.classify(SRC, resp(403), None)[0] == doctor.FAIL
    assert doctor.classify(SRC, None, "ConnectError")[0] == doctor.FAIL
    assert doctor.classify(Source("m", "M", None, "pf", "find it"), None, None) == (doctor.WARN, "find it")


def test_db_check_creates_schema_and_seed(tmp_path):
    url = f"sqlite:///{tmp_path / 't.db'}"
    checks = {c.name: c for c in doctor.check_db(url)}
    assert checks["Connect"].status == doctor.OK
    assert checks["Migrations"].detail.startswith("at revision ")
    assert checks["SQLite WAL mode"].status == doctor.OK
    assert checks["Seeded local user"].status == doctor.OK
    # second run is idempotent
    assert all(c.status == doctor.OK for c in doctor.check_db(url))


def test_check_sources_uses_client(monkeypatch):
    monkeypatch.setattr(doctor, "SOURCES", [SRC, Source("m", "M", None, "pf", "later")])
    client = PoliteClient(check_robots=False, min_interval=0,
                          transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"a" * 900)))
    out = doctor.check_sources(client)
    assert [c.status for c in out] == [doctor.OK, doctor.WARN]


def test_html_report(tmp_path):
    p = tmp_path / "r.html"
    doctor.write_html([doctor.Check("g", "<n>", doctor.FAIL, "d", "https://x")], p)
    text = p.read_text()
    assert "&lt;n&gt;" in text and "1 failed" in text
