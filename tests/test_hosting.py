"""Hosted-site features: Google sign-in, sessions, roles, cross-site protection, admin changes with undo, the
response cache, and moving the local user's saved work into the separate users database."""

import base64
import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
import respx
import sqlalchemy as sa
from fastapi.testclient import TestClient
from httpx import Response

from nps import auth as oidc
from nps.api.app import create_app
from nps.auth import AuthSettings
from nps.db import DB, UserDB, get_user_db
from nps.users import store

SITE = "https://nps.example"
KEY = b"k" * 40
SETTINGS = AuthSettings("google", "cid.apps.googleusercontent.com", "secret", SITE, KEY, frozenset({"boss@example.com"}))


@pytest.fixture
def market(tmp_path):
    return DB(f"sqlite:///{tmp_path / 'm.db'}")


@pytest.fixture
def hosted(market):
    return TestClient(create_app(lambda: market, auth=SETTINGS), base_url=SITE)


def _jwt(claims: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


def sign_in(client: TestClient, email="ana@example.com", sub="g-1", name="Ana", verified=True, next_path="/portfolio", **over):
    r = client.get(f"/auth/login?next={next_path}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(oidc.AUTH_URL)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["scope"] == ["openid email profile"] and q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == [f"{SITE}/auth/callback"]
    flow = oidc.unsign(KEY, client.cookies.get("nps_signin"))
    claims = {"iss": "https://accounts.google.com", "aud": SETTINGS.client_id, "exp": time.time() + 300, "nonce": flow["nonce"],
              "sub": sub, "email": email, "email_verified": verified, "name": name, **over}
    with respx.mock:
        respx.post(oidc.TOKEN_URL).mock(return_value=Response(200, json={"id_token": _jwt(claims)}))
        return client.get(f"/auth/callback?code=abc&state={q['state'][0]}", follow_redirects=False)


# ---------------------------------------------------------------------------------------------- sign-in
def test_local_mode_needs_no_sign_in(market):
    c = TestClient(create_app(lambda: market, auth=AuthSettings()))
    me = c.get("/api/me").json()
    assert me == {"mode": "local", "signed_in": True, "user": {"id": 1, "name": "local", "email": None, "role": "admin", "picture": None}}
    assert c.post("/api/screens", json={"name": "x", "rule": {}}).status_code == 200


def test_visitor_can_browse_but_not_save(hosted):
    assert hosted.get("/api/me").json() == {"mode": "google", "signed_in": False, "user": None}
    assert hosted.get("/api/portfolios").json() == [] and hosted.get("/api/screens").json() == []
    r = hosted.post("/api/portfolios", json={"name": "x", "items": [{"scheme": "PFM003:SCHEME E - TIER I", "amount": 1}]})
    assert r.status_code == 401 and "Sign in" in r.json()["detail"]


def test_google_sign_in_creates_account_and_session(hosted):
    r = sign_in(hosted)
    assert r.status_code == 303 and r.headers["location"] == "/portfolio"
    cookie = r.headers["set-cookie"]
    assert "nps_session=" in cookie and "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    me = hosted.get("/api/me").json()
    assert me["signed_in"] and me["user"]["email"] == "ana@example.com" and me["user"]["role"] == "member"
    pid = hosted.post("/api/portfolios", json={"name": "Mine", "items": [{"scheme": "PFM003:SCHEME E - TIER I", "amount": 5}]}).json()["id"]
    assert [p["id"] for p in hosted.get("/api/portfolios").json()] == [pid]
    udb = get_user_db()
    with udb.engine.connect() as c:  # only a hash of the cookie is stored
        tok = hosted.cookies.get("nps_session")
        assert c.execute(sa.select(udb.t.user_session.c.token_hash)).scalar() == store.token_hash(tok) != tok


def test_admin_emails_become_admin(hosted):
    sign_in(hosted, email="Boss@Example.com", sub="g-boss")
    assert hosted.get("/api/me").json()["user"]["role"] == "admin"


@pytest.mark.parametrize("over,msg", [({"aud": "someone-else"}, "not meant for this site"), ({"nonce": "x"}, "did not match"),
                                      ({"iss": "https://evil.example"}, "not meant for this site"), ({"exp": 1}, "expired")])
def test_bad_google_answers_are_refused(hosted, over, msg):
    r = sign_in(hosted, **over)
    assert r.status_code == 400 and msg in r.text and "nps_session" not in r.headers.get("set-cookie", "")


def test_unverified_email_refused(hosted):
    assert sign_in(hosted, verified=False).status_code == 400


def test_state_must_match(hosted):
    hosted.get("/auth/login", follow_redirects=False)
    assert "expired" in hosted.get("/auth/callback?code=abc&state=forged", follow_redirects=False).text


@pytest.mark.parametrize("nxt", ["https://evil.example/", "//evil.example", "/\\evil"])
def test_never_redirects_off_site(nxt):
    assert oidc.safe_next(nxt) == "/"


def test_sign_out_ends_the_session(hosted):
    sign_in(hosted)
    assert hosted.post("/auth/logout").json() == {"signed_out": True}
    assert hosted.get("/api/me").json()["signed_in"] is False


def test_switched_off_account_cannot_sign_in(hosted):
    sign_in(hosted, email="boss@example.com", sub="g-boss")
    boss = hosted.cookies.get("nps_session")
    hosted.cookies.clear()
    sign_in(hosted)
    ana = hosted.get("/api/me").json()["user"]["id"]
    hosted.cookies.clear()
    hosted.cookies.set("nps_session", boss)
    assert hosted.post(f"/api/admin/users/{ana}/disabled", json={"disabled": True}).status_code == 200
    hosted.cookies.clear()
    assert sign_in(hosted).status_code == 403


def test_delete_my_account_removes_everything(hosted):
    sign_in(hosted)
    hosted.post("/api/screens", json={"name": "s", "rule": {"a": 1}})
    exported = hosted.get("/api/me/export")
    assert exported.json()["saved_screens"] == [{"page": "screener", "name": "s", "rule": {"a": 1}}]
    assert hosted.request("DELETE", "/api/me", json={"confirm": "nope"}).status_code == 400
    assert hosted.request("DELETE", "/api/me", json={"confirm": "DELETE"}).json() == {"deleted": True}
    udb = get_user_db()
    with udb.engine.connect() as c:
        assert c.execute(sa.select(sa.func.count()).select_from(udb.t.saved_screen)).scalar() == 0
        assert c.execute(sa.select(sa.func.count()).select_from(udb.t.user_session)).scalar() == 0
    assert hosted.get("/api/me").json()["signed_in"] is False


# ---------------------------------------------------------------------------------------------- protection
def test_cross_site_writes_refused(hosted):
    sign_in(hosted)
    r = hosted.post("/api/screens", json={"name": "s", "rule": {}}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert hosted.post("/api/screens", json={"name": "s", "rule": {}}, headers={"origin": SITE}).status_code == 200


def test_operator_tools_hidden_from_public(hosted):
    assert hosted.get("/api/content/runs").status_code == 404
    sign_in(hosted)
    assert hosted.get("/api/annotate/options").status_code == 404  # members too
    hosted.cookies.clear()
    sign_in(hosted, email="boss@example.com", sub="g-boss")
    assert hosted.get("/api/annotate/options").status_code != 404


def test_roles_guard_admin_pages(hosted):
    assert hosted.get("/api/admin/status").status_code == 401
    sign_in(hosted)
    assert hosted.get("/api/admin/status").status_code == 403
    assert hosted.get("/api/admin/users").status_code == 403


# ---------------------------------------------------------------------------------------------- admin + undo
def test_role_change_is_recorded_and_undoable(hosted):
    sign_in(hosted)
    ana = hosted.get("/api/me").json()["user"]["id"]
    hosted.cookies.clear()
    sign_in(hosted, email="boss@example.com", sub="g-boss")
    r = hosted.post(f"/api/admin/users/{ana}/role", json={"role": "editor", "note": "helps with uploads"}).json()
    assert r["role"] == "editor"
    users = {u["email"]: u for u in hosted.get("/api/admin/users").json()}
    assert users["ana@example.com"]["role"] == "editor"
    hist = hosted.get("/api/admin/audit").json()
    assert hist[0]["action"] == "user.role" and hist[0]["before"] == {"role": "member"} and hist[0]["after"] == {"role": "editor"}
    assert hist[0]["actor_email"] == "boss@example.com" and hist[0]["can_undo"]
    assert hosted.post(f"/api/admin/audit/{hist[0]['id']}/undo").json() == {"undone": hist[0]["id"]}
    assert {u["email"]: u for u in hosted.get("/api/admin/users").json()}["ana@example.com"]["role"] == "member"
    assert hosted.post(f"/api/admin/audit/{hist[0]['id']}/undo").status_code == 400  # only once
    me = hosted.get("/api/me").json()["user"]["id"]
    assert hosted.post(f"/api/admin/users/{me}/role", json={"role": "member"}).status_code == 400  # never yourself


def test_quarantine_resolve_needs_reason_and_undo_reopens(hosted, market):
    with market.engine.begin() as c:
        qid = c.execute(market.t.quarantine.insert().values(source="mf_hsbc", reason="layout changed")).inserted_primary_key[0]
    sign_in(hosted, email="boss@example.com", sub="g-boss")
    assert hosted.get("/api/meta").json()["open_quarantine"] == 1
    assert hosted.post(f"/api/admin/quarantine/{qid}/resolve", json={}).status_code == 400
    aid = hosted.post(f"/api/admin/quarantine/{qid}/resolve", json={"note": "HSBC changed sheet names; adapter fixed"}).json()["audit_id"]
    assert hosted.get("/api/meta").json()["open_quarantine"] == 0  # cached answer refreshed at once
    hosted.post(f"/api/admin/audit/{aid}/undo")
    assert hosted.get("/api/meta").json()["open_quarantine"] == 1


def test_upload_rejects_non_spreadsheets(hosted):
    sign_in(hosted, email="boss@example.com", sub="g-boss")
    assert hosted.put("/api/admin/inbox?filename=x.exe", content=b"MZ").status_code == 400
    assert hosted.put("/api/admin/inbox?filename=x.xlsx", content=b"").status_code == 400


# ---------------------------------------------------------------------------------------------- cache
def test_cache_hits_304_and_gzip(market):
    c = TestClient(create_app(lambda: market, auth=AuthSettings()))
    a = c.get("/api/assets")
    assert a.headers["x-cache"] == "MISS" and a.headers["etag"]
    b = c.get("/api/assets")
    assert b.headers["x-cache"] == "HIT" and b.json() == a.json() and b.headers["etag"] == a.headers["etag"]
    nm = c.get("/api/assets", headers={"if-none-match": a.headers["etag"]})
    assert nm.status_code == 304 and nm.content == b""
    gz = c.get("/api/assets", headers={"accept-encoding": "gzip"})
    assert gz.headers.get("content-encoding") == "gzip" and gz.json() == a.json()
    assert c.app.state.response_cache.stats()["hits"] >= 2


def test_cache_follows_data_changes(market):
    c = TestClient(create_app(lambda: market, auth=AuthSettings()))
    e1 = c.get("/api/meta").headers["etag"]
    with market.engine.begin() as conn:  # a job runs
        conn.execute(market.t.run_log.insert().values(job="daily", status="running"))
    c.app.state.version.bump()  # (the 2-second version check, skipped in tests)
    r = c.get("/api/meta")
    assert r.headers["x-cache"] == "MISS" and r.headers["etag"] != e1


def test_personal_answers_never_cached(hosted):
    sign_in(hosted)
    for path in ("/api/me", "/api/portfolios", "/api/screens"):
        assert "x-cache" not in hosted.get(path).headers
    assert hosted.get("/api/me").headers["cache-control"] == "no-store"


# ---------------------------------------------------------------------------------------------- moving old data
def test_legacy_saved_work_moves_once(market):
    with market.engine.begin() as c:
        c.execute(market.t.saved_screen.insert().values(user_id=1, name="Tracker rules", page="tracker", rule_json='{"r":1}'))
        c.execute(market.t.portfolio.insert().values(user_id=1, name="Old", input_json='[{"scheme":"PFM003:SCHEME E - TIER I","amount":"5"}]'))
    udb = get_user_db()
    assert store.import_legacy(market, udb) == {"portfolio": 1, "saved_screen": 1}
    assert store.import_legacy(market, udb) == {"skipped": "already imported"}
    c = TestClient(create_app(lambda: market, auth=AuthSettings()))
    assert c.get("/api/screens?page=tracker").json()[0]["name"] == "Tracker rules"
    assert c.get("/api/portfolios").json()[0]["items"] == [{"asset": "nps", "key": "PFM003:SCHEME E - TIER I", "amount": "5"}]


def test_users_database_must_be_separate(monkeypatch):
    from nps import config

    monkeypatch.setattr(config, "USER_DATABASE_URL", config.DATABASE_URL)
    with pytest.raises(RuntimeError, match="different database"):
        UserDB.default_url()


def test_settings_from_env_fail_fast():
    with pytest.raises(oidc.AuthConfigError, match="GOOGLE_CLIENT_ID"):
        AuthSettings.from_env({"NPS_AUTH": "google"})
    with pytest.raises(oidc.AuthConfigError, match="32"):
        AuthSettings.from_env({"NPS_AUTH": "google", "GOOGLE_CLIENT_ID": "a", "GOOGLE_CLIENT_SECRET": "b",
                               "NPS_PUBLIC_URL": SITE, "NPS_SECRET_KEY": "short"})
    s = AuthSettings.from_env({"NPS_AUTH": "google", "GOOGLE_CLIENT_ID": "a", "GOOGLE_CLIENT_SECRET": "b", "NPS_PUBLIC_URL": SITE + "/",
                               "NPS_SECRET_KEY": "x" * 64, "NPS_ADMIN_EMAILS": " A@b.com ,c@d.com"})
    assert s.public_url == SITE and s.admin_emails == {"a@b.com", "c@d.com"} and AuthSettings.from_env({}).mode == "local"
