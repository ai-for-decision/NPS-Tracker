"""Sign-in settings and the Google OpenID Connect steps (no web framework code here).

Two modes, chosen by environment variables:
- local  (default, the operator's own computer): no sign-in; everyone is the local admin. Nothing changes.
- google (a hosted server): "Sign in with Google" for everyone; saving needs an account; roles decide the rest.

Google flow: authorisation code + PKCE (S256) + state + nonce. The ID token is received directly from Google's
token endpoint over TLS, which OpenID Connect Core 1.0 §3.1.3.7 allows in place of checking its signature; its
issuer, audience, expiry, nonce and email_verified are still checked. Only the scopes "openid email profile" are
asked for, so Google shares name, email and picture and nothing else.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")


class AuthConfigError(RuntimeError):
    pass


class SignInError(ValueError):
    pass


@dataclass(frozen=True)
class AuthSettings:
    mode: str = "local"
    client_id: str = ""
    client_secret: str = ""
    public_url: str = ""                    # e.g. https://mmr-nps.duckdns.org (no trailing slash)
    secret_key: bytes = b""
    admin_emails: frozenset[str] = field(default_factory=frozenset)
    session_days: int = 30

    @property
    def hosted(self) -> bool:
        return self.mode == "google"

    @property
    def secure_cookies(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def redirect_uri(self) -> str:
        return f"{self.public_url}/auth/callback"

    @property
    def origin(self) -> str:
        return self.public_url

    @classmethod
    def from_env(cls, env=None) -> "AuthSettings":
        env = os.environ if env is None else env
        mode = env.get("NPS_AUTH", "local").strip().lower()
        if mode == "local":
            return cls()
        if mode != "google":
            raise AuthConfigError("NPS_AUTH must be 'local' or 'google'")
        missing = [k for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "NPS_PUBLIC_URL", "NPS_SECRET_KEY") if not env.get(k)]
        if missing:
            raise AuthConfigError(f"NPS_AUTH=google needs {', '.join(missing)} (see docs/hosting.md)")
        key = env["NPS_SECRET_KEY"].encode()
        if len(key) < 32:
            raise AuthConfigError("NPS_SECRET_KEY must be at least 32 characters (make one with: openssl rand -hex 32)")
        public = env["NPS_PUBLIC_URL"].rstrip("/")
        if not public.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise AuthConfigError("NPS_PUBLIC_URL must be https:// (http only for localhost tests)")
        admins = frozenset(e.strip().lower() for e in env.get("NPS_ADMIN_EMAILS", "").split(",") if e.strip())
        return cls("google", env["GOOGLE_CLIENT_ID"], env["GOOGLE_CLIENT_SECRET"], public, key, admins,
                   int(env.get("NPS_SESSION_DAYS", "30")))


# ---------------------------------------------------------------------------------------------- signed values
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(key: bytes, payload: dict, max_age: int) -> str:
    body = _b64(json.dumps({**payload, "exp": int(time.time()) + max_age}, separators=(",", ":")).encode())
    mac = _b64(hmac.new(key, body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}"


def unsign(key: bytes, value: str | None) -> dict | None:
    if not value or value.count(".") != 1:
        return None
    body, mac = value.split(".")
    good = _b64(hmac.new(key, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(mac, good):
        return None
    try:
        data = json.loads(_unb64(body))
    except ValueError:
        return None
    return data if data.get("exp", 0) >= time.time() else None


# ---------------------------------------------------------------------------------------------- the flow
def safe_next(path: str | None) -> str:
    """Only same-site paths: never redirect to another website after sign-in."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path or len(path) > 300:
        return "/"
    return path


def begin(s: AuthSettings, next_path: str | None) -> tuple[str, str]:
    """Returns (Google URL to send the browser to, signed cookie value holding state/nonce/verifier)."""
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = _b64(hashlib.sha256(verifier.encode()).digest())
    url = AUTH_URL + "?" + urlencode({
        "client_id": s.client_id, "redirect_uri": s.redirect_uri, "response_type": "code", "scope": "openid email profile",
        "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    return url, sign(s.secret_key, {"state": state, "nonce": nonce, "verifier": verifier, "next": safe_next(next_path)}, 600)


def finish(s: AuthSettings, cookie: str | None, code: str | None, state: str | None, client: httpx.Client | None = None) -> tuple[dict, str]:
    """Checks the callback and returns (verified identity claims, path to go back to)."""
    pending = unsign(s.secret_key, cookie)
    if not pending or not state or not hmac.compare_digest(pending["state"], state):
        raise SignInError("The sign-in link expired or was opened in another browser. Please try again.")
    if not code:
        raise SignInError("Google did not complete the sign-in.")
    http = client or httpx.Client(timeout=15)
    try:
        r = http.post(TOKEN_URL, data={"code": code, "client_id": s.client_id, "client_secret": s.client_secret,
                                       "redirect_uri": s.redirect_uri, "grant_type": "authorization_code",
                                       "code_verifier": pending["verifier"]})
    finally:
        if client is None:
            http.close()
    if r.status_code != 200 or "id_token" not in r.json():
        raise SignInError("Google refused the sign-in code.")
    claims = _claims(r.json()["id_token"])
    if claims.get("iss") not in ISSUERS or claims.get("aud") != s.client_id:
        raise SignInError("The sign-in answer was not meant for this site.")
    if int(claims.get("exp", 0)) < time.time() - 60:
        raise SignInError("The sign-in answer has expired.")
    if not hmac.compare_digest(str(claims.get("nonce", "")), pending["nonce"]):
        raise SignInError("The sign-in answer did not match this request.")
    if not claims.get("sub") or not claims.get("email") or claims.get("email_verified") not in (True, "true"):
        raise SignInError("Your Google account needs a verified email address.")
    return claims, pending["next"]


def _claims(id_token: str) -> dict:
    parts = id_token.split(".")
    if len(parts) != 3:
        raise SignInError("Malformed sign-in answer.")
    try:
        return json.loads(_unb64(parts[1]))
    except ValueError:
        raise SignInError("Malformed sign-in answer.") from None
