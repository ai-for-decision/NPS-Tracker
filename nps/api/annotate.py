"""Live annotator API (/api/annotate): used by the browser script annotator/nps-annotator.user.js while you
talk over a RupeeVest or NSE page.

  GET  /api/annotate/options               categories and months that have data
  GET  /api/annotate/entities?month&category  every fund and holding in scope, with spoken aliases and card data
  POST /api/annotate/match                 which of them a sentence names (corrections first, longest name wins)
  GET  /api/annotate/sample                the October sample video, line by line, for the demo button
  POST /api/annotate/sessions              save a session log to content/sessions/
  GET  /api/annotate/sessions              list saved sessions

Reads the local database only; the only thing it writes is session files. Browser pages from RupeeVest and NSE
may call it (CORS, see app.py); requests must be JSON, so an ordinary web form elsewhere cannot post to it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from nps.api.content import SAMPLE, category_options
from nps.content import annotate, transcript
from nps.db import DB

ALLOWED_ORIGINS = ("https://www.rupeevest.com", "https://rupeevest.com", "https://www.nseindia.com")
_CATEGORY = r"^[A-Za-z]{1,20}$"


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

    return r
