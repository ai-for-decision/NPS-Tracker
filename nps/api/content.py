"""Content studio API: turn a video transcript into chapters, titles, descriptions and social posts.

Wraps nps.content.pipeline (the same code as `nps content make/render`). Runs are folders under
reports/content/; nothing here writes to the database.
"""

from __future__ import annotations

from datetime import date

import sqlalchemy as sa
import yaml
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from nps import config
from nps.content import generate, glossary, pipeline
from nps.db import DB

SAMPLE = config.ROOT / "tests" / "golden" / "content" / "2026-10-multi-asset.youtube.txt"
CATEGORY_LABELS = {"Multi": "Multi asset", "Small": "Small cap", "Mid": "Mid cap", "Flexi": "Flexi cap",
                   "LM": "Large & mid cap", "Focused": "Focused", "Innovation": "Innovation"}


def category_options(db: DB) -> list[dict]:
    """Fund categories with the months that have loaded portfolios (newest first) and how many funds each."""
    t = db.t
    with db.engine.connect() as c:
        rows = c.execute(
            sa.select(t.scheme.c.category, t.scheme_month.c.month, sa.func.count().label("n"))
            .join(t.scheme_month, t.scheme_month.c.scheme_key == t.scheme.c.scheme_key)
            .where(t.scheme.c.category.is_not(None))
            .group_by(t.scheme.c.category, t.scheme_month.c.month)).all()
    cats: dict[str, dict] = {}
    for x in rows:
        m = x.month if isinstance(x.month, date) else date.fromisoformat(str(x.month))
        c = cats.setdefault(x.category, {"code": x.category, "label": CATEGORY_LABELS.get(x.category, x.category), "months": {}})
        c["months"][m.isoformat()] = x.n
    out = []
    for code in [k for k in CATEGORY_LABELS if k in cats] + sorted(k for k in cats if k not in CATEGORY_LABELS):
        c = cats[code]
        out.append({**c, "months": [{"month": m, "funds": n} for m, n in sorted(c["months"].items(), reverse=True)]})
    return out


class NewRun(BaseModel):
    transcript: str = Field(min_length=1, max_length=2_000_000)
    source_name: str = "transcript.txt"
    month: date
    category: str | None = "Multi"
    title: str = Field(default="", max_length=120)
    video_url: str = Field(default="", max_length=300)
    use_ai: bool = True


class Reply(BaseModel):
    reply: str = Field(min_length=1, max_length=2_000_000)


class GlossaryText(BaseModel):
    text: str = Field(max_length=200_000)


def router(db_dep) -> APIRouter:
    r = APIRouter(prefix="/api/content")

    def _folder(run_id: str):
        try:
            return pipeline.run_folder(run_id)
        except FileNotFoundError:
            raise HTTPException(404, "No such video. It may have been deleted from reports/content.") from None

    @r.get("/options")
    def options(db: DB = Depends(db_dep)):
        """Categories and months that have fund data, so the form only offers choices that will work."""
        return {"categories": category_options(db), "ai_ready": generate.has_credentials(), "model": generate.MODEL,
                "sample_available": SAMPLE.exists()}

    @r.get("/sample")
    def sample():
        """The October 2026 multi-asset video's transcript, to try the studio without a video of your own."""
        if not SAMPLE.exists():
            raise HTTPException(404, "Sample transcript not found.")
        return {"transcript": SAMPLE.read_text(encoding="utf-8"), "source_name": SAMPLE.name, "month": "2026-10-01",
                "category": "Multi", "title": "Multi Asset October 2026", "video_url": "https://youtu.be/vfI4P8kC294"}

    @r.get("/runs")
    def runs():
        return {"runs": pipeline.list_runs()}

    @r.post("/runs")
    def create(body: NewRun, db: DB = Depends(db_dep)):
        try:
            res = pipeline.make_text(body.transcript, body.source_name, body.month.replace(day=1), body.category, None,
                                     body.title.strip(), body.video_url.strip(), body.use_ai, db)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except generate.GenerationError as e:
            # The prompt was written before the API call; the page can fall back to copy-paste.
            raise HTTPException(502, f"{e} You can still copy the prompt into Claude instead.") from None
        return pipeline.run_detail(res.folder)

    @r.get("/runs/{run_id}")
    def detail(run_id: str):
        return pipeline.run_detail(_folder(run_id))

    @r.post("/runs/{run_id}/reply")
    def reply(run_id: str, body: Reply):
        folder = _folder(run_id)
        try:
            pipeline.save_reply(folder, body.reply)
        except pipeline.ReplyError as e:
            raise HTTPException(400, str(e)) from None
        return pipeline.run_detail(folder)

    @r.get("/glossary")
    def get_glossary():
        p = glossary.GLOSSARY_PATH
        path = str(p.relative_to(config.ROOT)) if p.is_relative_to(config.ROOT) else str(p)
        return {"text": p.read_text(encoding="utf-8") if p.exists() else "", "path": path}

    @r.put("/glossary")
    def put_glossary(body: GlossaryText):
        """Save the word list after checking it is valid and has the expected sections."""
        try:
            data = yaml.safe_load(body.text) or {}
        except yaml.YAMLError as e:
            mark = getattr(e, "problem_mark", None)
            where = f" (line {mark.line + 1})" if mark else ""
            raise HTTPException(400, f"The word list has a formatting error{where}. Check the indentation and colons.") from None
        if not isinstance(data, dict):
            raise HTTPException(400, "The word list must have sections like 'corrections:' and 'aliases:'.")
        for key, kind in (("corrections", dict), ("topics", dict), ("aliases", dict), ("disclaimer", str)):
            if key in data and data[key] is not None and not isinstance(data[key], kind):
                raise HTTPException(400, f"'{key}' is not in the expected shape; compare with the examples at the top.")
        glossary.GLOSSARY_PATH.write_text(body.text, encoding="utf-8")
        return {"ok": True}

    return r
