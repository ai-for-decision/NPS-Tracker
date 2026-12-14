"""Data access for the users database. The API and admin pages call these functions; nothing else touches the
user tables directly, so rules (ownership, roles, audit) live in one place.

Sessions: the browser holds a random 256-bit token; only its SHA-256 is stored. A lookup is cached in memory for
a minute so signed-in pages don't hit the database on every request; any change to a user clears their entries.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

import sqlalchemy as sa

from nps.db import UserDB

ROLES = ("member", "editor", "admin")
LOCAL_USER_ID = 1


@dataclass(frozen=True)
class Viewer:
    id: int
    name: str
    email: str | None
    role: str
    picture: str | None = None

    def at_least(self, role: str) -> bool:
        return ROLES.index(self.role) >= ROLES.index(role)

    def public(self) -> dict:
        return asdict(self)


LOCAL_VIEWER = Viewer(LOCAL_USER_ID, "local", None, "admin")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(x) -> datetime | None:
    if x is None:
        return None
    if isinstance(x, str):
        x = datetime.fromisoformat(x)
    return x if x.tzinfo else x.replace(tzinfo=timezone.utc)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class NotFound(LookupError):
    pass


class Forbidden(PermissionError):
    pass


# ---------------------------------------------------------------------------------------------- users
def _viewer(row) -> Viewer:
    return Viewer(row.id, row.name, row.email, row.role, row.picture)


def get_user(db: UserDB, uid: int) -> Viewer | None:
    with db.engine.connect() as c:
        r = c.execute(sa.select(db.t.app_user).where(db.t.app_user.c.id == uid)).first()
    return _viewer(r) if r else None


def sign_in_google(db: UserDB, sub: str, email: str, name: str, picture: str | None, admin_emails: frozenset[str]) -> Viewer:
    """Create or update the account for a verified Google identity. Emails listed in NPS_ADMIN_EMAILS are always admin."""
    u = db.t.app_user
    email = email.strip().lower()
    with db.engine.begin() as c:
        row = c.execute(sa.select(u).where(u.c.google_sub == sub)).first()
        if row is None:  # same person, new Google id? Never merge on email alone: Google ids are the identity.
            if c.execute(sa.select(u.c.id).where(u.c.email == email)).first():
                c.execute(u.update().where(u.c.email == email).values(email=None))  # free the address for the true owner
            role = "admin" if email in admin_emails else "member"
            uid = c.execute(u.insert().values(google_sub=sub, email=email, name=(name or email)[:100], picture=picture,
                                              role=role, last_login_at=_now())).inserted_primary_key[0]
        else:
            if row.disabled:
                raise Forbidden("this account has been switched off by an administrator")
            uid = row.id
            vals = dict(email=email, name=(name or email)[:100], picture=picture, last_login_at=_now())
            if email in admin_emails:
                vals["role"] = "admin"
            c.execute(u.update().where(u.c.id == uid).values(**vals))
        row = c.execute(sa.select(u).where(u.c.id == uid)).first()
    forget_user(uid)
    return _viewer(row)


def list_users(db: UserDB) -> list[dict]:
    u, p, s = db.t.app_user, db.t.portfolio, db.t.saved_screen
    pc = sa.select(sa.func.count()).where(p.c.user_id == u.c.id).scalar_subquery()
    sc = sa.select(sa.func.count()).where(s.c.user_id == u.c.id).scalar_subquery()
    with db.engine.connect() as c:
        rows = c.execute(sa.select(u, pc.label("portfolios"), sc.label("screens"))
                         .where(u.c.google_sub.is_not(None)).order_by(u.c.created_at.desc())).all()
    return [{"id": r.id, "name": r.name, "email": r.email, "role": r.role, "disabled": bool(r.disabled),
             "created_at": str(r.created_at), "last_login_at": str(r.last_login_at) if r.last_login_at else None,
             "portfolios": r.portfolios, "screens": r.screens} for r in rows]


def set_role(db: UserDB, actor: Viewer, uid: int, role: str, note: str | None = None) -> dict:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if uid == actor.id:
        raise Forbidden("you can't change your own role")
    return _change_user(db, actor, uid, "user.role", "role", role, note)


def set_disabled(db: UserDB, actor: Viewer, uid: int, disabled: bool, note: str | None = None) -> dict:
    if uid == actor.id:
        raise Forbidden("you can't switch off your own account")
    out = _change_user(db, actor, uid, "user.disable", "disabled", bool(disabled), note)
    if disabled:
        revoke_all_sessions(db, uid)
    return out


def _change_user(db: UserDB, actor: Viewer, uid: int, action: str, field: str, value, note) -> dict:
    u = db.t.app_user
    with db.engine.begin() as c:
        row = c.execute(sa.select(u).where(u.c.id == uid, u.c.google_sub.is_not(None))).first()
        if row is None:
            raise NotFound(uid)
        before = getattr(row, field)
        before = bool(before) if field == "disabled" else before
        c.execute(u.update().where(u.c.id == uid).values(**{field: value}))
        aid = record(c, db, actor.id, action, "user", str(uid), {field: before}, {field: value}, note)
    forget_user(uid)
    return {"audit_id": aid, field: value}


def delete_account(db: UserDB, uid: int) -> None:
    """Everything the person saved goes with the account (foreign keys cascade). Admin history keeps the event,
    with the actor set to nobody."""
    if uid == LOCAL_USER_ID:
        raise Forbidden("the local operator account can't be deleted")
    with db.engine.begin() as c:
        c.execute(db.t.app_user.delete().where(db.t.app_user.c.id == uid))
    forget_user(uid)


def export_user(db: UserDB, uid: int) -> dict:
    t = db.t
    with db.engine.connect() as c:
        user = c.execute(sa.select(t.app_user).where(t.app_user.c.id == uid)).first()
        if user is None:
            raise NotFound(uid)
        pf = c.execute(sa.select(t.portfolio).where(t.portfolio.c.user_id == uid)).all()
        sc = c.execute(sa.select(t.saved_screen).where(t.saved_screen.c.user_id == uid)).all()
        wl = c.execute(sa.select(t.watchlist).where(t.watchlist.c.user_id == uid)).all()
        items = c.execute(sa.select(t.watchlist_item).where(t.watchlist_item.c.watchlist_id.in_([w.id for w in wl]))).all() if wl else []
        al = c.execute(sa.select(t.alert_subscription).where(t.alert_subscription.c.user_id == uid)).all()
    return {
        "exported_at": _now().isoformat(),
        "account": {"name": user.name, "email": user.email, "role": user.role, "created_at": str(user.created_at)},
        "portfolios": [{"name": p.name, "items": json.loads(p.input_json), "updated_at": str(p.updated_at)} for p in pf],
        "saved_screens": [{"page": s.page, "name": s.name, "rule": json.loads(s.rule_json)} for s in sc],
        "watchlists": [{"name": w.name, "items": [{"asset_class": i.asset_class, "key": i.item_key}
                                                  for i in items if i.watchlist_id == w.id]} for w in wl],
        "alerts": [{"kind": a.kind, "params": json.loads(a.params_json), "channel": a.channel, "active": bool(a.active)} for a in al],
    }


# ---------------------------------------------------------------------------------------------- sessions
_cache: dict[str, tuple[float, Viewer | None]] = {}
_cache_lock = threading.Lock()
CACHE_SECONDS = 60
TOUCH_EVERY = timedelta(minutes=10)


def create_session(db: UserDB, uid: int, days: int, user_agent: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    with db.engine.begin() as c:
        c.execute(db.t.user_session.insert().values(token_hash=token_hash(token), user_id=uid, last_seen_at=_now(),
                                                    expires_at=_now() + timedelta(days=days),
                                                    user_agent=(user_agent or "")[:200] or None))
    return token


def viewer_for_token(db: UserDB, token: str | None) -> Viewer | None:
    if not token or len(token) > 100:
        return None
    h = token_hash(token)
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(h)
        if hit and hit[0] > now:
            return hit[1]
    s, u = db.t.user_session, db.t.app_user
    with db.engine.connect() as c:
        row = c.execute(sa.select(u, s.c.expires_at, s.c.last_seen_at).join(s, s.c.user_id == u.c.id)
                        .where(s.c.token_hash == h)).first()
    viewer = None
    if row is not None and not row.disabled and _utc(row.expires_at) > _now():
        viewer = _viewer(row)
        if row.last_seen_at is None or _utc(row.last_seen_at) < _now() - TOUCH_EVERY:  # at most one write per 10 min
            with db.engine.begin() as c:
                c.execute(s.update().where(s.c.token_hash == h).values(last_seen_at=_now()))
    with _cache_lock:
        if len(_cache) > 50_000:
            _cache.clear()
        _cache[h] = (now + CACHE_SECONDS, viewer)
    return viewer


def revoke_session(db: UserDB, token: str | None) -> None:
    if not token:
        return
    h = token_hash(token)
    with db.engine.begin() as c:
        c.execute(db.t.user_session.delete().where(db.t.user_session.c.token_hash == h))
    with _cache_lock:
        _cache.pop(h, None)


def revoke_all_sessions(db: UserDB, uid: int) -> None:
    with db.engine.begin() as c:
        c.execute(db.t.user_session.delete().where(db.t.user_session.c.user_id == uid))
    forget_user(uid)


def purge_expired_sessions(db: UserDB) -> int:
    with db.engine.begin() as c:
        return c.execute(db.t.user_session.delete().where(db.t.user_session.c.expires_at < _now())).rowcount


def forget_user(uid: int) -> None:
    with _cache_lock:
        for h in [h for h, (_, v) in _cache.items() if v is not None and v.id == uid]:
            del _cache[h]


def clear_session_cache() -> None:
    with _cache_lock:
        _cache.clear()


# ---------------------------------------------------------------------------------------------- saved work
def _owned_crud(table_name: str, scope_cols: tuple[str, ...], body_col: str):
    """List / save (create or replace by name) / delete for one user-owned table. Rows are always filtered by
    user_id, so one person can never read or change another's work."""

    def list_(db: UserDB, uid: int, **scope) -> list[dict]:
        t = db.t.__getattr__(table_name)
        q = sa.select(t).where(t.c.user_id == uid, *[t.c[k] == v for k, v in scope.items()]).order_by(t.c.name)
        with db.engine.connect() as c:
            return [{"id": r.id, "name": r.name, "data": json.loads(getattr(r, body_col))} for r in c.execute(q)]

    def save(db: UserDB, uid: int, name: str, data, **scope) -> int:
        t = db.t.__getattr__(table_name)
        with db.engine.begin() as c:
            existing = c.execute(sa.select(t.c.id).where(t.c.user_id == uid, t.c.name == name,
                                                         *[t.c[k] == v for k, v in scope.items()])).scalar()
            vals = {body_col: json.dumps(data, separators=(",", ":")), "updated_at": sa.func.current_timestamp()}
            if existing:
                c.execute(t.update().where(t.c.id == existing).values(**vals))
                return existing
            return c.execute(t.insert().values(user_id=uid, name=name, **scope, **vals)).inserted_primary_key[0]

    def delete(db: UserDB, uid: int, rid: int) -> bool:
        t = db.t.__getattr__(table_name)
        with db.engine.begin() as c:
            return bool(c.execute(t.delete().where(t.c.id == rid, t.c.user_id == uid)).rowcount)

    return list_, save, delete


list_portfolios, save_portfolio, delete_portfolio = _owned_crud("portfolio", (), "input_json")
list_screens, save_screen, delete_screen = _owned_crud("saved_screen", ("page",), "rule_json")


# ---------------------------------------------------------------------------------------------- admin history
UNDO: dict[str, Callable] = {}  # action -> fn(context, audit_row, actor) restoring "before"; registered by owners


def record(c, db: UserDB, actor_id: int | None, action: str, target_type: str, target_id: str, before, after, note=None) -> int:
    return c.execute(db.t.audit_log.insert().values(
        actor_id=actor_id, action=action, target_type=target_type, target_id=target_id,
        before_json=None if before is None else json.dumps(before, default=str),
        after_json=None if after is None else json.dumps(after, default=str), note=note)).inserted_primary_key[0]


def list_audit(db: UserDB, limit: int = 100, before_id: int | None = None) -> list[dict]:
    a, u = db.t.audit_log, db.t.app_user
    q = (sa.select(a, u.c.name.label("actor_name"), u.c.email.label("actor_email"))
         .join(u, u.c.id == a.c.actor_id, isouter=True).order_by(a.c.id.desc()).limit(max(1, min(limit, 500))))
    if before_id:
        q = q.where(a.c.id < before_id)
    with db.engine.connect() as c:
        rows = c.execute(q).all()
    return [{"id": r.id, "at": str(r.at), "actor": r.actor_name or "(deleted account)", "actor_email": r.actor_email,
             "action": r.action, "target_type": r.target_type, "target_id": r.target_id,
             "before": json.loads(r.before_json) if r.before_json else None,
             "after": json.loads(r.after_json) if r.after_json else None, "note": r.note,
             "undone_at": str(r.undone_at) if r.undone_at else None, "can_undo": r.action in UNDO and not r.undone_at}
            for r in rows]


def undo(db: UserDB, audit_id: int, actor: Viewer, context=None) -> dict:
    a = db.t.audit_log
    with db.engine.connect() as c:
        row = c.execute(sa.select(a).where(a.c.id == audit_id)).first()
    if row is None:
        raise NotFound(audit_id)
    if row.undone_at:
        raise ValueError("already undone")
    fn = UNDO.get(row.action)
    if fn is None:
        raise ValueError(f"{row.action} can't be undone")
    fn(context, row, actor)
    with db.engine.begin() as c:
        c.execute(a.update().where(a.c.id == audit_id).values(undone_at=_now(), undone_by=actor.id))
        record(c, db, actor.id, "undo", "audit", str(audit_id), None, {"undid": row.action}, None)
    return {"undone": audit_id}


def _undo_user_field(field: str):
    def fn(ctx, row, actor: Viewer):
        db: UserDB = ctx["user_db"]
        before = json.loads(row.before_json)[field]
        with db.engine.begin() as c:
            c.execute(db.t.app_user.update().where(db.t.app_user.c.id == int(row.target_id)).values(**{field: before}))
        forget_user(int(row.target_id))
    return fn


UNDO["user.role"] = _undo_user_field("role")
UNDO["user.disable"] = _undo_user_field("disabled")


# ---------------------------------------------------------------------------------------------- one-off move
LEGACY_TABLES = (("portfolio", "input_json"), ("saved_screen", "rule_json"))


def import_legacy(market_db, db: UserDB) -> dict:
    """Before v2 the local user's portfolios and saved screens lived in nps.db. Copy them once into the users
    database (user 1); the old tables are left untouched and are no longer read."""
    m = db.t.user_meta
    with db.engine.connect() as c:
        if c.execute(sa.select(m.c.value).where(m.c.key == "legacy_imported")).first():
            return {"skipped": "already imported"}
    copied = {}
    with market_db.engine.connect() as mc, db.engine.begin() as c:
        for table, body in LEGACY_TABLES:
            if not hasattr(market_db.t, table):
                continue
            old = market_db.t.__getattr__(table)
            new = db.t.__getattr__(table)
            n = 0
            for r in mc.execute(sa.select(old).where(old.c.user_id == LOCAL_USER_ID)):
                vals = {"user_id": LOCAL_USER_ID, "name": r.name, body: getattr(r, body)}
                if table == "saved_screen":
                    vals["page"] = r.page
                exists = c.execute(sa.select(new.c.id).where(*[new.c[k] == v for k, v in vals.items() if k != body])).first()
                if not exists:
                    c.execute(new.insert().values(**vals))
                    n += 1
            copied[table] = n
        c.execute(m.insert().values(key="legacy_imported", value=json.dumps({"at": _now().isoformat(), **copied})))
    return copied
