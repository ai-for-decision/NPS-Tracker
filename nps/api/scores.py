"""Fund scorecard API, and the on-screen overlay for recording (OBS browser source at /overlay)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from nps.compute import scorecard
from nps.compute.holding_change import prev_month
from nps.db import DB
from nps.overlay import scenes

PAGE = Path(scenes.__file__).parent / "overlay.html"


class Show(BaseModel):
    scene: str
    category: str | None = None
    month: date | None = None
    fund: str | None = None
    pillar: str | None = None
    index: int = Field(default=0, ge=0, le=100)
    side: str | None = None


class Key(BaseModel):
    """A hotkey pressed on RupeeVest: which key, and which fund page it was pressed on."""
    key: str  # card | next | board | caught | hide
    group: str = ""  # e.g. multi2, or multi on the screener page


def router(db_dep) -> APIRouter:
    r = APIRouter()
    cache: dict[tuple, dict] = {}
    screen = scenes.Screen()

    def stamp(db: DB) -> tuple:
        """Changes when new data or new settings arrive, so cached report cards are dropped."""
        t = db.t
        with db.engine.connect() as c:
            return (tuple(c.execute(sa.select(sa.func.max(t.run_log.c.id), sa.func.max(t.run_log.c.finished_at))).first()),
                    tuple(c.execute(sa.select(sa.func.count(), sa.func.max(t.scheme_month.c.month))).first()),
                    scorecard.CONFIG.stat().st_mtime_ns)

    def options(db: DB) -> list[dict]:
        """Categories and the months that can be scored: portfolios known at the start of the month, NAVs to its end."""
        t, floor = db.t, scorecard.load_config()["rules"]["min_peers"]
        with db.engine.connect() as c:
            have: dict[tuple[str, date], int] = {}
            for cat, m, n in c.execute(sa.select(t.scheme.c.category, t.scheme_month.c.month, sa.func.count())
                                       .join(t.scheme_month, t.scheme_month.c.scheme_key == t.scheme.c.scheme_key)
                                       .where(t.scheme.c.category.is_not(None)).group_by(t.scheme.c.category, t.scheme_month.c.month)):
                have[(cat, scorecard._d(m))] = n
            last_nav = c.execute(sa.select(sa.func.max(t.nav_daily.c.nav_date)).where(t.nav_daily.c.code.like("MF%"))).scalar()
        if last_nav is None:
            return []
        out = []
        for cat in scenes.CATEGORY_LABELS:
            need = min(floor, max([n for (k, _), n in have.items() if k == cat], default=floor))
            ms = sorted({m for (k, m), n in have.items() if k == cat and have.get((cat, prev_month(m)), 0) >= min(need, 3)
                         and (scorecard.month_end(m) - scorecard._d(last_nav)).days <= 3}, reverse=True)
            if ms:
                out.append({"category": cat, "label": scenes.CATEGORY_LABELS[cat], "months": ms})
        return out

    def get(db: DB, category: str | None, month: date | None) -> dict:
        opts = options(db)
        o = next((x for x in opts if x["category"] == category), None) if category else (opts[0] if opts else None)
        if o is None:
            raise HTTPException(404, "No fund portfolios are loaded for this category yet.")
        if month is None:
            month = o["months"][0]
        if month not in o["months"]:
            raise HTTPException(404, f"{month:%b %Y} cannot be scored yet: it needs the portfolios of the month before and NAVs up to the month-end.")
        k = (o["category"], month, stamp(db))
        if k not in cache:
            if len(cache) > 60:
                cache.clear()
            rep = scorecard.report(db, o["category"], month)
            before = {}
            if prev_month(month) in o["months"]:
                before = {f["key"]: f["rank"] for f in scorecard.report(db, o["category"], prev_month(month))["funds"]}
            mine = my_funds(rep)
            for f in rep["funds"]:
                f["prev_rank"], f["mine"] = before.get(f["key"]), f["key"] in mine
            cache[k] = rep
        return cache[k]

    def my_funds(rep: dict) -> set[str]:
        names = {v.casefold() for v in scorecard.load_config()["mmr_groups"].values()}
        return {f["key"] for f in rep["funds"] if f["name"].casefold() in names}

    def show(db: DB, s: Show) -> dict:
        if s.scene not in scenes.KINDS:
            raise HTTPException(400, "unknown scene")
        if s.scene == "hide":
            return screen.show({"kind": "hide"}, {**screen.request, "scene": "hide"}, s.side)
        rep = get(db, s.category, s.month)
        fund = s.fund
        try:
            scene = scenes.build(rep, s.scene, scorecard.load_config()["verdict_words"], fund=fund, pillar=s.pillar, index=s.index, mine=my_funds(rep))
        except LookupError as e:
            raise HTTPException(404, str(e)) from None
        return screen.show(scene, {"scene": s.scene, "category": rep["category"], "month": rep["month"], "fund": fund, "pillar": s.pillar, "index": s.index}, s.side)

    @r.get("/api/scores/options")
    def api_options(db: DB = Depends(db_dep)):
        return options(db)

    @r.get("/api/scores")
    def api_scores(category: str | None = None, month: date | None = None, db: DB = Depends(db_dep)):
        return get(db, category, month)

    @r.get("/api/overlay")
    def api_state():
        return screen.state()

    @r.post("/api/overlay")
    def api_show(s: Show, db: DB = Depends(db_dep)):
        return show(db, s)

    @r.post("/api/overlay/key")
    def api_key(k: Key, db: DB = Depends(db_dep)):
        """The same screen, driven from RupeeVest. The group in the page address says which fund you are looking at."""
        groups = scorecard.load_config()["mmr_groups"]
        fund = cat = None
        with db.engine.connect() as c:
            rows = {x.display_name.casefold(): x for x in c.execute(sa.select(db.t.scheme.c.scheme_key, db.t.scheme.c.display_name, db.t.scheme.c.category)
                                                                     .where(db.t.scheme.c.category.is_not(None), db.t.scheme.c.display_name.is_not(None)))}
        if k.group in groups:
            x = rows.get(groups[k.group].casefold())
            if x is None:
                raise HTTPException(404, f"{groups[k.group]} (group {k.group}) is not in the tracker. Check mmr_groups in content/scorecard.yaml.")
            fund, cat = x.scheme_key, x.category
        else:  # the screener page: group=multi etc.
            x = next((rows.get(v.casefold()) for g, v in groups.items() if k.group and g.rstrip("0123456789") == k.group and rows.get(v.casefold())), None)
            cat = x.category if x is not None else screen.request.get("category")
        last = screen.request
        fund = fund or (last.get("fund") if last.get("category") == cat else None)
        if k.key == "hide":
            return show(db, Show(scene="hide"))
        if k.key in ("board", "caught"):
            return show(db, Show(scene=k.key, category=cat))
        if fund is None:
            raise HTTPException(404, "Open a fund's page first.")
        if k.key == "card":
            return show(db, Show(scene="card", category=cat, fund=fund))
        if k.key == "next":
            if last.get("fund") == fund and last.get("scene") == "call":
                return show(db, Show(scene="call", category=cat, fund=fund, index=last.get("index", 0) + 1))
            if last.get("fund") == fund and last.get("scene") == "card":
                return show(db, Show(scene="call", category=cat, fund=fund))
            return show(db, Show(scene="card", category=cat, fund=fund))
        raise HTTPException(400, "unknown key")

    @r.get("/overlay", include_in_schema=False)
    def page():
        return FileResponse(PAGE, headers={"Cache-Control": "no-store"})

    return r
