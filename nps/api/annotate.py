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
  GET  /api/annotate/sessions/{id}/export/{style}.zip?format=png|jpg&size=  every card of a session, ready to post
  GET|PUT|DELETE /api/annotate/sessions/{id}/edits   your edits to the cards (words, which cards, names, funds shown)
  GET|PUT /api/annotate/brand, PUT|DELETE /api/annotate/brand/logo   channel name, @handle, accent colour, logo

Reads the local database only. It writes only files in content/: session logs, your card edits (content/edits),
the brand kit (content/brand.yaml, content/brand/logo.png) and the chosen style (content/post_style.yaml). Browser pages from RupeeVest and NSE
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
from nps.content import annotate, brand, card_themes, edits, posts, transcript
from nps.db import DB

ALLOWED_ORIGINS = ("https://www.rupeevest.com", "https://rupeevest.com", "https://www.nseindia.com")
_CATEGORY = r"^[A-Za-z]{1,20}$"


THUMB_WIDTHS = (270, 540, 1080)


class StyleChoice(BaseModel):
    style: str = Field(min_length=1, max_length=40)
    size: str | None = Field(default=None, max_length=20)


class BrandSettings(BaseModel):
    channel_name: str = Field(min_length=1, max_length=120)
    handle: str = Field(default="", max_length=40)
    accent: str | None = Field(default=None, max_length=10)


class LogoUpload(BaseModel):
    data_url: str = Field(min_length=20, max_length=3_000_000)


class _Renders:
    """Rendered cards: in memory, then on disk (reports/card-cache), drawn at most two at a time per lane so a page
    asking for dozens of thumbnails never starves the big preview or the rest of the app."""

    def __init__(self, size: int = 400):
        self.size, self.data, self.lock = size, OrderedDict(), threading.Lock()
        self.plans: dict = {}
        self.lanes = {"thumb": threading.BoundedSemaphore(2), "full": threading.BoundedSemaphore(2)}

    def plan(self, session_id: str, db) -> posts.Plan:
        path = annotate.session_path(session_id)
        key = (session_id, path.stat().st_mtime_ns, edits.stamp(session_id), id(db))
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

    def image(self, plan: posts.Plan, key: tuple, style: str, page: int, width: int, fmt: str, size: str = "portrait") -> bytes:
        import hashlib

        from nps import config

        kit = brand.load()
        k = (*key, edits.stamp(plan.session["id"]), kit.stamp(), style, size, page, width, fmt)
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
                im = posts.render_page(plan, page, style, size, kit)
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
        kit = brand.load()
        out = []
        for t in card_themes.THEMES.values():
            item = {"id": t.id, "name": t.name, "description": t.description, "best_for": t.best_for,
                    "swatches": t.swatches(),
                    "fonts": sorted({f.file.split("-")[0].split(".")[0] for f in (t.head, t.label, t.body, t.num)})}
            if kit.accent:
                exact = [card_themes.contrast(kit.accent, t.palette(k, tone).bg) >= 4.5 for k, tone in t.sample_tones()]
                item["brand_accent"] = "exact" if all(exact) else "adjusted"
            out.append(item)
        return {"default": posts.default_style(), "default_size": posts.default_size(), "styles": out,
                "sizes": [{"id": g.name, "label": g.label, "width": g.w, "height": g.h} for g in card_themes.SIZES.values()]}

    @r.put("/styles/default")
    def set_default(body: StyleChoice):
        _style(body.style)
        if body.size and body.size not in card_themes.SIZES:
            raise HTTPException(404, f"No size called '{body.size}'.")
        posts.set_default_style(body.style, body.size)
        return {"default": body.style, "default_size": posts.default_size()}

    # --- brand kit ----------------------------------------------------------------------------------------------

    def _brand_json():
        kit = brand.load()
        return {"channel_name": kit.channel_name, "handle": kit.handle, "accent": kit.accent,
                "has_logo": kit.logo is not None, "version": kit.stamp()}

    @r.get("/brand")
    def get_brand():
        return _brand_json()

    @r.put("/brand")
    def put_brand(body: BrandSettings):
        try:
            brand.save(body.channel_name, body.handle, body.accent)
        except brand.BrandError as e:
            raise HTTPException(400, str(e)) from None
        return _brand_json()

    @r.put("/brand/logo")
    def put_logo(body: LogoUpload):
        try:
            brand.save_logo(body.data_url)
        except brand.BrandError as e:
            raise HTTPException(400, str(e)) from None
        return _brand_json()

    @r.delete("/brand/logo")
    def delete_logo():
        brand.remove_logo()
        return _brand_json()

    @r.get("/brand/logo.png")
    def logo_png():
        if not brand.LOGO_FILE.exists():
            raise HTTPException(404, "No logo yet.")
        return Response(brand.LOGO_FILE.read_bytes(), media_type="image/png", headers={"Cache-Control": "no-cache"})

    def _plan(session_id: str, db):
        try:
            return _renders.plan(session_id, db)
        except FileNotFoundError:
            raise HTTPException(404, "No such session.") from None

    @r.get("/sessions/{session_id}/slides")
    def slides(session_id: str, db: DB = Depends(db_dep)):
        plan = _plan(session_id, db)
        return {"id": session_id, "title": plan.title, "month": plan.month.isoformat(),
                "pages": plan.describe(), "notes": plan.notes, "edits_version": edits.stamp(session_id)}

    @r.get("/sessions/{session_id}/edits")
    def get_edits(session_id: str, db: DB = Depends(db_dep)):
        plan = _plan(session_id, db)
        return {"id": session_id, **plan.editor(), "version": edits.stamp(session_id)}

    @r.put("/sessions/{session_id}/edits")
    def put_edits(session_id: str, body: edits.Edits, db: DB = Depends(db_dep)):
        plan = _plan(session_id, db)
        try:
            clean = edits.validate(body, {c["key"]: c for c in plan.candidates}, plan.facts_text())
        except edits.EditsError as e:
            raise HTTPException(400, {"problems": e.problems}) from None
        edits.save(session_id, clean)
        plan = _plan(session_id, db)
        return {"id": session_id, **plan.editor(), "version": edits.stamp(session_id), "pages": plan.describe()}

    @r.delete("/sessions/{session_id}/edits")
    def reset_edits(session_id: str, db: DB = Depends(db_dep)):
        _plan(session_id, db)
        edits.save(session_id, edits.Edits())
        plan = _plan(session_id, db)
        return {"id": session_id, **plan.editor(), "version": edits.stamp(session_id), "pages": plan.describe()}

    @r.post("/sessions/{session_id}/preview")
    def preview(session_id: str, body: edits.Edits, style: str = "midnight", size: str = "portrait", key: str = "title",
                db: DB = Depends(db_dep)):
        """One card with UNSAVED edits (the editor's live preview). `key` is the card's key, or title / closing."""
        base = _plan(session_id, db)
        try:
            clean = edits.validate(body, {c["key"]: c for c in base.candidates}, base.facts_text())
        except edits.EditsError as e:
            raise HTTPException(400, {"problems": e.problems}) from None
        plan = posts.plan_posts(annotate.session_path(session_id), db, edit=clean)
        pages = {"title": 1, "closing": plan.pages, **{s["key"]: s["page"] for s in plan.slides}}
        if key not in pages:
            raise HTTPException(404, "That card is not in the post with these edits.")
        with _renders.lanes["full"]:
            im = posts.render_page(plan, pages[key], _style(style), _size(size))
        from PIL import Image

        im = im.resize((540, round(im.height * 540 / im.width)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=88)
        return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    def _size(size: str) -> str:
        if size not in card_themes.SIZES:
            raise HTTPException(404, f"No size called '{size}'. Sizes: {', '.join(card_themes.SIZES)}.")
        return size

    @r.get("/sessions/{session_id}/render/{style_id}/{page_file}")
    def render(session_id: str, style_id: str, page_file: str, w: int = 540, size: str = "portrait",
               db: DB = Depends(db_dep)):
        m = re.fullmatch(r"(\d{1,2})\.(png|jpg)", page_file)
        if not m or w not in THUMB_WIDTHS:
            raise HTTPException(404, "Ask for <page>.png or <page>.jpg, width 270, 540 or 1080.")
        plan = _plan(session_id, db)
        page = int(m.group(1))
        if not 1 <= page <= plan.pages:
            raise HTTPException(404, f"This session has {plan.pages} cards.")
        path = annotate.session_path(session_id)
        data = _renders.image(plan, (session_id, path.stat().st_mtime_ns), _style(style_id), page, w, m.group(2), _size(size))
        return Response(data, media_type="image/jpeg" if m.group(2) == "jpg" else "image/png",
                        headers={"Cache-Control": "private, max-age=300"})

    @r.get("/sessions/{session_id}/export/{style_id}.zip")
    def export(session_id: str, style_id: str, format: str = Query("png", pattern="^(png|jpg)$"), size: str = "portrait",
               db: DB = Depends(db_dep)):
        plan = _plan(session_id, db)
        _style(style_id)
        _size(size)
        path = annotate.session_path(session_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            for k, name in enumerate(plan.files(format), start=1):
                z.writestr(name, _renders.image(plan, (session_id, path.stat().st_mtime_ns), style_id, k, 1080, format, size))
        fname = f"{session_id}-{style_id}-{size}-{format}.zip"
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    return r
