"""Admin and editor pages' API. Every change is written to the users database's audit_log (who, when, before,
after) and the reversible ones can be undone from the history.

Editors: see and resolve held-back (quarantined) files, upload monthly files from fund houses that forbid
automatic downloads, see run status. Admins: everything editors can, plus people and roles, and the history.
No endpoint here can type a number into the market data: resolving only records a decision, and uploads go
through the same parsers and load gates as fetched files (CLAUDE.md rule 2).
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone

import sqlalchemy as sa
from fastapi import APIRouter, Body, Depends, HTTPException, Request

from nps import config
from nps.users import store
from nps.users.store import Viewer

from nps.api.auth import require

editor, admin = require("editor"), require("admin")
UPLOAD_EXTS = {".xls", ".xlsx", ".xlsm", ".xlsb"}
UPLOAD_MAX = 25 << 20
_ingest_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc)


def _ctx(request: Request) -> dict:
    return {"user_db": request.app.state.user_db(), "db": request.app.state.db(), "version": request.app.state.version}


def _undo_quarantine(ctx, row, actor):
    db = ctx["db"]
    with db.engine.begin() as c:
        c.execute(db.t.quarantine.update().where(db.t.quarantine.c.id == int(row.target_id)).values(resolved_at=None))
    ctx["version"].bump()


store.UNDO["quarantine.resolve"] = _undo_quarantine


def router() -> APIRouter:
    r = APIRouter(prefix="/api/admin")

    # ------------------------------------------------------------------ people (admin)
    @r.get("/users")
    def users(request: Request, _: Viewer = Depends(admin)):
        return store.list_users(request.app.state.user_db())

    @r.post("/users/{uid}/role")
    def role(uid: int, request: Request, body: dict = Body(...), me: Viewer = Depends(admin)):
        try:
            return store.set_role(request.app.state.user_db(), me, uid, str(body.get("role")), body.get("note"))
        except store.NotFound:
            raise HTTPException(404, "no such account") from None
        except (store.Forbidden, ValueError) as e:
            raise HTTPException(400, str(e)) from None

    @r.post("/users/{uid}/disabled")
    def disabled(uid: int, request: Request, body: dict = Body(...), me: Viewer = Depends(admin)):
        try:
            return store.set_disabled(request.app.state.user_db(), me, uid, bool(body.get("disabled")), body.get("note"))
        except store.NotFound:
            raise HTTPException(404, "no such account") from None
        except store.Forbidden as e:
            raise HTTPException(400, str(e)) from None

    # ------------------------------------------------------------------ history (admin)
    @r.get("/audit")
    def audit(request: Request, limit: int = 100, before_id: int | None = None, _: Viewer = Depends(admin)):
        return store.list_audit(request.app.state.user_db(), limit, before_id)

    @r.post("/audit/{aid}/undo")
    def undo(aid: int, request: Request, me: Viewer = Depends(admin)):
        try:
            return store.undo(request.app.state.user_db(), aid, me, _ctx(request))
        except store.NotFound:
            raise HTTPException(404, "no such change") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    # ------------------------------------------------------------------ held-back files (editor)
    @r.get("/quarantine")
    def quarantine(request: Request, _: Viewer = Depends(editor)):
        db = request.app.state.db()
        q, rf = db.t.quarantine, db.t.raw_file
        with db.engine.connect() as c:
            rows = c.execute(sa.select(q, rf.c.first_url, rf.c.bytes, rf.c.sha256).join(rf, rf.c.id == q.c.raw_file_id, isouter=True)
                             .order_by(q.c.resolved_at.is_not(None), q.c.id.desc()).limit(300)).all()
        return [{"id": x.id, "source": x.source, "reason": x.reason, "created_at": str(x.created_at),
                 "resolved_at": str(x.resolved_at) if x.resolved_at else None,
                 "file": None if x.sha256 is None else {"url": x.first_url, "bytes": x.bytes, "sha256": x.sha256}} for x in rows]

    @r.post("/quarantine/{qid}/resolve")
    def resolve(qid: int, request: Request, body: dict = Body(default={}), me: Viewer = Depends(editor)):
        """Records that someone looked at it and why it can be closed (e.g. "site sent an empty file; retried next
        day"). It does NOT load the file: data only enters through the parsers and load gates."""
        note = (body.get("note") or "").strip()[:500]
        if not note:
            raise HTTPException(400, "say why it can be closed")
        ctx = _ctx(request)
        db, udb = ctx["db"], ctx["user_db"]
        with db.engine.begin() as c:
            row = c.execute(sa.select(db.t.quarantine).where(db.t.quarantine.c.id == qid)).first()
            if row is None:
                raise HTTPException(404, "no such held-back file")
            if row.resolved_at:
                raise HTTPException(400, "already resolved")
            c.execute(db.t.quarantine.update().where(db.t.quarantine.c.id == qid).values(resolved_at=_now()))
        with udb.engine.begin() as c:
            aid = store.record(c, udb, me.id, "quarantine.resolve", "quarantine", str(qid), {"resolved_at": None},
                               {"resolved_at": "now", "source": row.source, "reason": row.reason}, note)
        request.app.state.version.bump()
        return {"resolved": qid, "audit_id": aid}

    # ------------------------------------------------------------------ uploads (editor)
    @r.put("/inbox")
    async def upload(request: Request, filename: str, me: Viewer = Depends(editor)):
        """Body = the file itself. Saved into the inbox folder, then the normal inbox job identifies, checks and
        loads it, exactly as when the operator drops a file into ~/NPS Inbox."""
        name = re.sub(r"[^A-Za-z0-9 ._()&-]", "_", filename).strip(" .")[:120]
        ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
        if not name or ext not in UPLOAD_EXTS:
            raise HTTPException(400, f"only spreadsheet files ({', '.join(sorted(UPLOAD_EXTS))})")
        body = await request.body()
        if not body or len(body) > UPLOAD_MAX:
            raise HTTPException(413 if body else 400, "file is empty or larger than 25 MB")
        import asyncio

        result = await asyncio.to_thread(_ingest, request, name, body)
        udb = request.app.state.user_db()
        with udb.engine.begin() as c:
            store.record(c, udb, me.id, "inbox.upload", "file", name, None,
                         {"bytes": len(body), "loaded": result.get("loaded"), "errors": result.get("errors")}, None)
        return result

    # ------------------------------------------------------------------ status (editor)
    @r.get("/status")
    def status(request: Request, _: Viewer = Depends(editor)):
        db = request.app.state.db()
        rl, q = db.t.run_log, db.t.quarantine
        with db.engine.connect() as c:
            runs = c.execute(sa.select(rl).order_by(rl.c.id.desc()).limit(12)).all()
            open_q = c.execute(sa.select(sa.func.count()).select_from(q).where(q.c.resolved_at.is_(None))).scalar()
        udb = request.app.state.user_db()
        with udb.engine.connect() as c:
            people = c.execute(sa.select(sa.func.count()).select_from(udb.t.app_user).where(udb.t.app_user.c.google_sub.is_not(None))).scalar()
            sessions = c.execute(sa.select(sa.func.count()).select_from(udb.t.user_session)).scalar()
        cache = getattr(request.app.state, "response_cache", None)
        return {"runs": [{"id": x.id, "job": x.job, "status": x.status, "started_at": str(x.started_at),
                          "finished_at": str(x.finished_at) if x.finished_at else None,
                          "summary": _summary(x.detail)} for x in runs],
                "open_quarantine": open_q, "people": people, "sessions": sessions,
                "data_version": request.app.state.version(), "cache": cache.stats() if cache else None,
                "mode": request.app.state.auth.mode}

    return r


def _summary(detail: str | None) -> dict:
    try:
        d = json.loads(detail or "{}")
    except ValueError:
        return {}
    keep = ("errors", "loaded", "portfolios_loaded", "mf_loaded", "latest_nav_date", "error")
    return {k: d[k] for k in keep if k in d}


def _ingest(request: Request, name: str, body: bytes) -> dict:
    from nps.cli import _compute
    from nps.doctor import log_run
    from nps.jobs import inbox

    db = request.app.state.db()
    with _ingest_lock:  # one upload at a time: the inbox folder is shared
        config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
        (config.INBOX_DIR / name).write_bytes(body)
        with db.engine.begin() as c:
            run_id = c.execute(db.t.run_log.insert().values(job="ingest", status="running")).inserted_primary_key[0]
        status, d = "failed", {}
        try:
            res = inbox.ingest(db)
            d = {"file": name, "loaded": res.loaded, "already_loaded": res.already, "errors": res.attention}
            if res.loaded:
                d.update(_compute(db))
            status = "partial" if res.attention else "ok"
        except Exception as e:
            d = {"file": name, "error": f"{type(e).__name__}: {e}"}
        finally:
            with db.engine.begin() as c:
                c.execute(db.t.run_log.update().where(db.t.run_log.c.id == run_id).values(
                    status=status, finished_at=_now(), detail=json.dumps(d, default=str)))
            log_run(f"ingest(upload) {status} " + json.dumps(d, default=str)[:500])
    request.app.state.version.bump()
    return {"status": status, **{k: d.get(k) for k in ("file", "loaded", "already_loaded", "errors", "error")}}
