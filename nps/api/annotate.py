"""Live annotator API (/api/annotate): used by the browser script annotator/nps-annotator.user.js while you
talk over a RupeeVest or NSE page.

  GET  /api/annotate/options               categories and months that have data
  GET  /api/annotate/entities?month&category  every fund and holding in scope, with spoken aliases and card data
  POST /api/annotate/match                 which of them a sentence names (corrections first, longest name wins)
  GET  /api/annotate/sample                the October sample video, line by line, for the demo button
  POST /api/annotate/sessions              save a session log to content/sessions/
  GET  /api/annotate/sessions              list saved sessions
  GET  /api/annotate/styles                the post-card styles, and which one the morning routine uses
  PUT  /api/annotate/styles/default        choose that style (writes content/post_style.yaml)
  GET  /api/annotate/sessions/{id}/slides  what each card of a session shows
  GET  /api/annotate/sessions/{id}/render/{style}/{page}.{png|jpg}?w=  one card, in a style (previews)
  GET  /api/annotate/sessions/{id}/export/{style}.zip?format=png|jpg  every card of a session, ready to post

Reads the local database only; the only thing it writes is session files. Browser pages from RupeeVest and NSE
may call it (CORS, see app.py); requests must be JSON, so an ordinary web form elsewhere cannot post to it.
"""

from __future__ import annotations

import io
import re
import threading
import zipfile
from collections import OrderedDict

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from nps.api.content import SAMPLE, category_options
from nps.content import annotate, card_themes, posts, transcript
from nps.db import DB

ALLOWED_ORIGINS = ("https://www.rupeevest.com", "https://rupeevest.com", "https://www.nseindia.com")
_CATEGORY = r"^[A-Za-z]{1,20}$"


THUMB_WIDTHS = (270, 540, 1080)


class StyleChoice(BaseModel):
    style: str = Field(min_length=1, max_length=40)


class _Renders:
    """Rendered cards: in memory, then on disk (reports/card-cache), drawn at most two at a time per lane so a page
    asking for dozens of thumbnails never starves the big preview or the rest of the app."""

    def __init__(self, size: int = 400):
        self.size, self.data, self.lock = size, OrderedDict(), threading.Lock()
        self.plans: dict = {}
        self.lanes = {"thumb": threading.BoundedSemaphore(2), "full": threading.BoundedSemaphore(2)}

    def plan(self, session_id: str, db) -> posts.Plan:
        path = annotate.session_path(session_id)
        key = (session_id, path.stat().st_mtime_ns, id(db))
        with self.lock:
            hit = self.plans.get(key)
        if hit is None:
            hit = posts.plan_posts(path, db)
            with self.lock:
                if len(self.plans) > 8:
                    self.plans.clear()
                self.plans[key] = hit
        return hit

    @staticmethod
    def _code_version() -> str:
        from pathlib import Path

        here = Path(posts.__file__).parent
        return "-".join(str((here / f).stat().st_mtime_ns) for f in ("cards.py", "card_themes.py", "posts.py"))

    def image(self, plan: posts.Plan, key: tuple, style: str, page: int, width: int, fmt: str) -> bytes:
        import hashlib

        from nps import config

        k = (*key, style, page, width, fmt)
        with self.lock:
            if k in self.data:
                self.data.move_to_end(k)
                return self.data[k]
        digest = hashlib.sha256(repr((k, self._code_version())).encode()).hexdigest()[:32]
        disk = config.REPORTS_DIR / "card-cache" / f"{digest}.{fmt}"
        if disk.exists():
            out = disk.read_bytes()
        else:
            with self.lanes["full" if width == 1080 else "thumb"]:
                im = posts.render_page(plan, page, style)
            if width != im.width:
                from PIL import Image

                im = im.resize((width, round(im.height * width / im.width)), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            if fmt == "jpg":
                im.convert("RGB").save(buf, "JPEG", quality=88 if width < 1080 else 92, optimize=True)
            else:
                im.convert("RGB").save(buf, "PNG", optimize=width == 1080)
            out = buf.getvalue()
            try:
                disk.parent.mkdir(parents=True, exist_ok=True)
                tmp = disk.with_suffix(".tmp")
                tmp.write_bytes(out)
                tmp.replace(disk)
            except OSError:
                pass  # the cache is only a speed-up
        with self.lock:
            self.data[k] = out
            while len(self.data) > self.size:
                self.data.popitem(last=False)
        return out


_renders = _Renders()


def _style(style_id: str) -> str:
    if style_id not in card_themes.THEMES:
        raise HTTPException(404, f"No style called '{style_id}'.")
    return style_id


class MatchRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    month: str
    category: str | None = Field(default="Multi", pattern=_CATEGORY)


def _month(s: str):
    try:
        return annotate.parse_month(s)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


def router(db_dep) -> APIRouter:
    r = APIRouter(prefix="/api/annotate")

    @r.get("/options")
    def options(db: DB = Depends(db_dep)):
        return {"categories": category_options(db), "sample_available": SAMPLE.exists()}

    @r.get("/entities")
    def entities(month: str, category: str | None = Query("Multi", pattern=_CATEGORY), db: DB = Depends(db_dep)):
        idx = annotate.entity_index(db, _month(month), category)
        return {"month": idx.month.isoformat(), "category": category, "entities": idx.all_json()}

    @r.post("/match")
    def match(body: MatchRequest, db: DB = Depends(db_dep)):
        idx = annotate.entity_index(db, _month(body.month), body.category)
        return {"month": idx.month.isoformat(), "category": body.category, **idx.match(body.text)}

    @r.get("/sample")
    def sample():
        """The October 2026 multi-asset video as timed lines, so the demo button can replay it."""
        if not SAMPLE.exists():
            raise HTTPException(404, "Sample transcript not found.")
        segs = transcript.load(SAMPLE)
        return {"month": "2026-10", "category": "Multi", "title": "Multi Asset October 2026 (demo)",
                "lines": [{"t": s.start, "text": s.text} for s in segs]}

    @r.get("/sessions")
    def sessions():
        return {"sessions": annotate.list_sessions()}

    @r.post("/sessions")
    async def save(request: Request):
        # Parsed by hand to check the size first, so the JSON-only rule is enforced here too.
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "Send the session as JSON (Content-Type: application/json).")
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > annotate.MAX_SESSION_BYTES:
            raise HTTPException(413, f"Session is too large; the limit is {annotate.MAX_SESSION_BYTES:,} bytes.")
        raw = await request.body()
        try:
            s = annotate.parse_session(raw)
        except annotate.SessionError as e:
            raise HTTPException(413 if len(raw) > annotate.MAX_SESSION_BYTES else 400, str(e)) from None
        path = annotate.save_session(s)
        return {"id": path.stem, "file": f"content/sessions/{path.name}", "utterances": len(s.utterances)}

    @r.get("/styles")
    def styles():
        out = []
        for t in card_themes.THEMES.values():
            out.append({"id": t.id, "name": t.name, "description": t.description, "best_for": t.best_for,
                        "swatches": t.swatches(),
                        "fonts": sorted({f.file.split("-")[0].split(".")[0] for f in (t.head, t.label, t.body, t.num)})})
        return {"default": posts.default_style(), "styles": out}

    @r.put("/styles/default")
    def set_default(body: StyleChoice):
        _style(body.style)
        posts.set_default_style(body.style)
        return {"default": body.style}

    def _plan(session_id: str, db):
        try:
            return _renders.plan(session_id, db)
        except FileNotFoundError:
            raise HTTPException(404, "No such session.") from None

    @r.get("/sessions/{session_id}/slides")
    def slides(session_id: str, db: DB = Depends(db_dep)):
        plan = _plan(session_id, db)
        return {"id": session_id, "title": plan.session["title"], "month": plan.month.isoformat(),
                "pages": plan.describe(), "notes": plan.notes}

    @r.get("/sessions/{session_id}/render/{style_id}/{page_file}")
    def render(session_id: str, style_id: str, page_file: str, w: int = 540, db: DB = Depends(db_dep)):
        m = re.fullmatch(r"(\d{1,2})\.(png|jpg)", page_file)
        if not m or w not in THUMB_WIDTHS:
            raise HTTPException(404, "Ask for <page>.png or <page>.jpg, width 270, 540 or 1080.")
        plan = _plan(session_id, db)
        page = int(m.group(1))
        if not 1 <= page <= plan.pages:
            raise HTTPException(404, f"This session has {plan.pages} cards.")
        path = annotate.session_path(session_id)
        data = _renders.image(plan, (session_id, path.stat().st_mtime_ns), _style(style_id), page, w, m.group(2))
        return Response(data, media_type="image/jpeg" if m.group(2) == "jpg" else "image/png",
                        headers={"Cache-Control": "private, max-age=300"})

    @r.get("/sessions/{session_id}/export/{style_id}.zip")
    def export(session_id: str, style_id: str, format: str = Query("png", pattern="^(png|jpg)$"), db: DB = Depends(db_dep)):
        plan = _plan(session_id, db)
        _style(style_id)
        path = annotate.session_path(session_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            for k, name in enumerate(plan.files(format), start=1):
                z.writestr(name, _renders.image(plan, (session_id, path.stat().st_mtime_ns), style_id, k, 1080, format))
        fname = f"{session_id}-{style_id}-{format}.zip"
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    return r
