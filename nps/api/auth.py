"""Who is asking: FastAPI dependencies and the sign-in routes.

Every endpoint states what it needs:
- get_viewer      -> Viewer or None (anyone may call)
- current_user    -> user id; 401 "Sign in with Google to save" for visitors (saving, deleting)
- optional_user   -> user id or None (listing your saved things: visitors simply have none)
- require(role)   -> Viewer with at least that role (editor / admin pages)
In local mode (the operator's computer) the viewer is always the local admin, so nothing changes there.
"""

from __future__ import annotations

import html
from urllib.parse import urlparse

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from nps import auth as oidc
from nps.users import store
from nps.users.store import LOCAL_VIEWER, Viewer

SESSION_COOKIE = "nps_session"
FLOW_COOKIE = "nps_signin"
# Paths for the operator's own tools (video annotator, post cards, OBS overlay): admin-only on a hosted server.
OPERATOR_PATHS = ("/api/annotate", "/api/content", "/api/overlay", "/overlay")


def get_viewer(request: Request) -> Viewer | None:
    st = request.app.state
    if not st.auth.hosted:
        return LOCAL_VIEWER
    return store.viewer_for_token(st.user_db(), request.cookies.get(SESSION_COOKIE))


def current_user(viewer: Viewer | None = Depends(get_viewer)) -> int:
    if viewer is None:
        raise HTTPException(401, "Sign in with Google to save.")
    return viewer.id


def optional_user(viewer: Viewer | None = Depends(get_viewer)) -> int | None:
    return viewer.id if viewer else None


def require(role: str):
    def dep(viewer: Viewer | None = Depends(get_viewer)) -> Viewer:
        if viewer is None:
            raise HTTPException(401, "Sign in first.")
        if not viewer.at_least(role):
            raise HTTPException(403, f"This needs the {role} role.")
        return viewer
    dep.__name__ = f"require_{role}"
    return dep


class OriginGuard:
    """Hosted mode only. (1) Requests that change something must come from our own pages: a different Origin (or
    Referer) is refused, on top of SameSite=Lax cookies. (2) The operator's tools answer only to admins."""

    def __init__(self, app, settings: oidc.AuthSettings) -> None:
        self.app, self.s = app, settings

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.s.hosted:
            return await self.app(scope, receive, send)
        path, method = scope["path"], scope["method"]
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        if method not in ("GET", "HEAD", "OPTIONS") and (path.startswith("/api/") or path.startswith("/auth/")):
            src = headers.get("origin") or headers.get("referer")
            if src:
                u = urlparse(src)
                if f"{u.scheme}://{u.netloc}" != self.s.origin:
                    return await JSONResponse({"detail": "Cross-site request refused."}, 403)(scope, receive, send)
        if any(path == p or path.startswith(p + "/") for p in OPERATOR_PATHS):
            from starlette.requests import Request as _R

            viewer = get_viewer(_R(scope))
            if viewer is None or not viewer.at_least("admin"):
                return await JSONResponse({"detail": "Not available on the public site."}, 404)(scope, receive, send)
        return await self.app(scope, receive, send)


def _cookie(resp, s: oidc.AuthSettings, name: str, value: str, max_age: int) -> None:
    resp.set_cookie(name, value, max_age=max_age, httponly=True, secure=s.secure_cookies, samesite="lax", path="/")


def _page(title: str, msg: str, status: int = 400) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><body style="font:16px/1.5 system-ui;max-width:32rem;margin:15vh auto;padding:0 1rem">
<h1 style="font-size:1.3rem">{html.escape(title)}</h1><p>{html.escape(msg)}</p><p><a href="/">Back to the tracker</a></p>""",
                        status, headers={"cache-control": "no-store"})


def router() -> APIRouter:
    r = APIRouter()

    @r.get("/auth/login", include_in_schema=False)
    def login(request: Request, next: str = "/"):
        s = request.app.state.auth
        if not s.hosted:
            return RedirectResponse(oidc.safe_next(next), 303)
        url, flow = oidc.begin(s, next)
        resp = RedirectResponse(url, 303)
        _cookie(resp, s, FLOW_COOKIE, flow, 600)
        resp.headers["cache-control"] = "no-store"
        return resp

    @r.get("/auth/callback", include_in_schema=False)
    def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
        s = request.app.state.auth
        if not s.hosted:
            return RedirectResponse("/", 303)
        if error:
            return _page("Sign-in cancelled", "Google sign-in was cancelled. Nothing was saved.")
        try:
            claims, nxt = oidc.finish(s, request.cookies.get(FLOW_COOKIE), code, state)
            udb = request.app.state.user_db()
            viewer = store.sign_in_google(udb, claims["sub"], claims["email"], claims.get("name") or "",
                                          claims.get("picture"), s.admin_emails)
        except oidc.SignInError as e:
            return _page("Couldn't sign you in", str(e))
        except store.Forbidden as e:
            return _page("Account switched off", str(e), 403)
        token = store.create_session(udb, viewer.id, s.session_days, request.headers.get("user-agent"))
        resp = RedirectResponse(nxt, 303)
        _cookie(resp, s, SESSION_COOKIE, token, s.session_days * 86400)
        resp.delete_cookie(FLOW_COOKIE, path="/")
        resp.headers["cache-control"] = "no-store"
        return resp

    @r.post("/auth/logout")
    def logout(request: Request):
        s = request.app.state.auth
        if s.hosted:
            store.revoke_session(request.app.state.user_db(), request.cookies.get(SESSION_COOKIE))
        resp = JSONResponse({"signed_out": True})
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    @r.get("/api/me")
    def me(request: Request, viewer: Viewer | None = Depends(get_viewer)):
        s = request.app.state.auth
        return JSONResponse({"mode": s.mode, "signed_in": viewer is not None, "user": viewer.public() if viewer else None},
                            headers={"cache-control": "no-store"})

    @r.get("/api/me/export")
    def export(request: Request, uid: int = Depends(current_user)):
        data = store.export_user(request.app.state.user_db(), uid)
        return JSONResponse(data, headers={"content-disposition": 'attachment; filename="my-nps-tracker-data.json"',
                                           "cache-control": "no-store"})

    @r.delete("/api/me")
    def delete_me(request: Request, body: dict = Body(...), uid: int = Depends(current_user)):
        if not request.app.state.auth.hosted:
            raise HTTPException(403, "There are no accounts on this computer.")
        if body.get("confirm") != "DELETE":
            raise HTTPException(400, 'Send {"confirm": "DELETE"} to delete your account and everything you saved.')
        udb = request.app.state.user_db()
        store.revoke_all_sessions(udb, uid)
        store.delete_account(udb, uid)
        resp = JSONResponse({"deleted": True})
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    return r
