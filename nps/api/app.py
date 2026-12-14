"""FastAPI app: reads only the local DB. Serves the built web app at / when present."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta

import sqlalchemy as sa
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from nps import assets, config
from nps.api.auth import OriginGuard, current_user, get_viewer, optional_user  # noqa: F401  (current_user re-exported)
from nps.api.cache import DataVersion, ResponseCache
from nps.auth import AuthSettings
from nps.compute.returns import PERIODS, display_pct
from nps.db import DB, UserDB, get_db, get_user_db
from nps.users import store

log = logging.getLogger("nps.api")

WEB_OUT = config.ROOT / "web" / "out"


def db_dep() -> DB:
    return get_db()


def user_db_dep() -> UserDB:
    return get_user_db()


# Market endpoints whose GET answers depend only on the data (never on who asks): cached until the data changes.
CACHEABLE = ("/api/meta", "/api/screener", "/api/holdings/schemes", "/api/tracker", "/api/popup", "/api/moves",
             "/api/mf/pending", "/api/analytics", "/api/overlap", "/api/company", "/api/scores", "/api/assets")
# Opened first after every start and data change, so the first visitor never waits.
WARM = ("/api/meta", "/api/screener", "/api/holdings/schemes", "/api/moves", "/api/analytics", "/api/assets")


class _ImmutableStatic(StaticFiles):
    """Next.js puts a content hash in every file name under /_next/static: browsers may keep them for a year."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code == 200 and path.startswith("static/"):
            resp.headers["cache-control"] = "public, max-age=31536000, immutable"
        return resp


def _d(x) -> date | None:
    return None if x is None else (x if isinstance(x, date) else date.fromisoformat(str(x)))


class _PathCORS(CORSMiddleware):
    """CORS headers for one URL prefix only; every other path behaves as if there were no CORS at all."""

    def __init__(self, app, prefix: str, **kw):
        super().__init__(app, **kw)
        self._inner, self._prefix = app, prefix

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope["path"].startswith(self._prefix):
            return await self._inner(scope, receive, send)
        return await super().__call__(scope, receive, send)


def create_app(db_factory=db_dep, user_db_factory=user_db_dep, auth: AuthSettings | None = None) -> FastAPI:
    auth = auth or AuthSettings.from_env()
    app = FastAPI(title="NPS Tracker API", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=_lifespan)
    app.state.auth, app.state.user_db, app.state.db = auth, user_db_factory, db_factory
    app.state.version = DataVersion(db_factory)
    from nps.api.auth import router as auth_router

    app.include_router(auth_router())
    from nps.api.admin import router as admin_router

    app.include_router(admin_router())
    from nps.api.holdings import router as holdings_router

    app.include_router(holdings_router(db_factory))
    from nps.api.analytics import router as analytics_router

    app.include_router(analytics_router(db_factory))
    from nps.api.exposure import router as exposure_router

    app.include_router(exposure_router(db_factory))
    from nps.api.content import router as content_router

    app.include_router(content_router(db_factory))
    from nps.api.annotate import ALLOWED_ORIGINS
    from nps.api.annotate import router as annotate_router

    app.include_router(annotate_router(db_factory))
    # The live annotator runs inside RupeeVest / NSE pages: only those sites, and only /api/annotate.
    app.add_middleware(_PathCORS, prefix="/api/annotate/", allow_origins=list(ALLOWED_ORIGINS),
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
    from nps.api.scores import router as scores_router

    app.include_router(scores_router(db_factory))

    @app.get("/api/assets")
    def asset_classes():
        """Asset classes a portfolio can hold, and which ones the X-ray can look through today."""
        return assets.public_list()


    @app.get("/api/meta")
    def meta(db: DB = Depends(db_factory)):
        t = db.t
        with db.engine.connect() as c:
            as_of = _d(c.execute(sa.select(sa.func.max(t.mart_variant_return.c.as_of))).scalar())
            last_ok = c.execute(sa.select(t.run_log.c.job, t.run_log.c.finished_at, t.run_log.c.status)
                                .where(t.run_log.c.status.in_(["ok", "partial"]))
                                .order_by(t.run_log.c.id.desc()).limit(1)).first()
            open_q = c.execute(sa.select(sa.func.count()).select_from(t.quarantine)
                               .where(t.quarantine.c.resolved_at.is_(None))).scalar()
            conflicts = c.execute(sa.select(sa.func.count()).select_from(t.nav_conflict)).scalar()
        return {
            "data_as_of": as_of,
            "last_run": None if not last_ok else {"job": last_ok.job, "finished_at": str(last_ok.finished_at), "status": last_ok.status},
            "open_quarantine": open_q,
            "nav_conflicts": conflicts,
            "periods": PERIODS,
        }

    @app.get("/api/screener")
    def screener(db: DB = Depends(db_factory)):
        t = db.t
        m = t.mart_variant_return
        with db.engine.connect() as c:
            as_ofs = [_d(r[0]) for r in c.execute(sa.select(m.c.as_of).distinct().order_by(m.c.as_of.desc()))]
            if not as_ofs:
                return {"as_of": None, "rows": []}
            as_of, prev = as_ofs[0], (as_ofs[1] if len(as_ofs) > 1 else None)
            meta_rows = c.execute(
                sa.select(t.variant.c.code, t.variant.c.plan, t.variant.c.short_label, t.variant.c.published_name,
                          t.variant.c.sector, t.variant.c.classified, t.scheme.c.scheme_key, t.scheme.c.family,
                          t.scheme.c.asset_class, t.scheme.c.tier, t.pension_fund.c.pfm_id,
                          t.pension_fund.c.short_name, t.pension_fund.c.name.label("pf_name"))
                .join(t.scheme, t.scheme.c.scheme_key == t.variant.c.scheme_key)
                .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id)
            ).all()
            rets = c.execute(sa.select(m).where(m.c.as_of.in_([a for a in (as_of, prev) if a]))).all()
            links = {r.code: (r.predecessor_code, _d(r.link_date)) for r in c.execute(sa.select(t.variant_link))}
            msf = {r.code: {"category": r.category, "equity_band": r.equity_band, "fixed_income_band": r.fixed_income_band,
                            "aum": r.aum_text, "as_on": r.as_on_text}
                   for r in c.execute(sa.select(t.msf_variant.c.code, t.msf_scheme).join(
                       t.msf_scheme, t.msf_scheme.c.id == t.msf_variant.c.msf_id))}
            spark_from = as_of - timedelta(days=366)
            spark = defaultdict(list)
            q = (sa.select(t.nav_daily.c.code, t.nav_daily.c.nav_date, t.nav_daily.c.nav_e6)
                 .where(t.nav_daily.c.nav_date >= spark_from).order_by(t.nav_daily.c.code, t.nav_daily.c.nav_date))
            for code, d, v in c.execute(q):
                spark[code].append((_d(d), v))
        pfs_per_family = defaultdict(set)
        for v in meta_rows:
            if v.classified:
                pfs_per_family[v.family].add(v.pfm_id)

        def family_group(v) -> str:
            if v.code in msf:
                return "MSF schemes"
            if not v.classified:
                return "Not in NPS Trust's scheme list"
            return v.family if len(pfs_per_family[v.family]) > 1 else "Fund-specific schemes"

        cur = defaultdict(dict)
        before = defaultdict(dict)
        for r in rets:
            (cur if _d(r.as_of) == as_of else before)[r.code][r.period] = r
        rows = []
        for v in meta_rows:
            pr = cur.get(v.code)
            if not pr:
                continue
            any_r = next(iter(pr.values()))
            returns = {}
            for p in PERIODS:
                r = pr.get(p)
                if r is None:
                    continue
                b = before.get(v.code, {}).get(p)
                returns[p] = {
                    "ret": None if r.ret_e6 is None else r.ret_e6 / 1_000_000,
                    "ret_2dp": display_pct(r.ret_e6),
                    "rank": r.rank, "rank_of": r.rank_of,
                    "rank_change": (b.rank - r.rank) if (b is not None and b.rank and r.rank) else None,
                    "start_date": _d(r.start_date), "method": r.method, "uses_link": bool(r.uses_link), "note": r.note,
                }
            pts = spark.get(v.code, [])
            weekly = [round(val / 1e6, 4) for i, (d, val) in enumerate(pts) if i % 5 == 0 or i == len(pts) - 1]
            rows.append({
                "code": v.code, "pfm_id": v.pfm_id, "pf": v.short_name or v.pf_name, "pf_name": v.pf_name,
                "scheme_key": v.scheme_key, "family": v.family, "family_group": family_group(v),
                "asset_class": v.asset_class, "tier": v.tier,
                "plan": v.plan, "sector": v.sector, "label": v.short_label or v.published_name,
                "name": v.published_name, "classified": bool(v.classified),
                "nav": any_r.end_nav_e6 / 1_000_000, "nav_date": _d(any_r.end_date),
                "link": None if v.code not in links else {"predecessor": links[v.code][0], "date": links[v.code][1]},
                "returns": returns, "spark": weekly, "msf": msf.get(v.code),
            })
        return {"as_of": as_of, "rank_change_vs": prev, "rows": rows}

    @app.get("/api/screens")
    def list_screens(page: str = "screener", udb: UserDB = Depends(user_db_factory), user: int | None = Depends(optional_user)):
        if user is None:
            return []
        return [{"id": x["id"], "name": x["name"], "rule": x["data"]} for x in store.list_screens(udb, user, page=page)]

    @app.post("/api/screens")
    def save_screen(body: dict, udb: UserDB = Depends(user_db_factory), user: int = Depends(current_user)):
        name, page, rule = (body.get("name") or "").strip()[:100], (body.get("page") or "screener")[:40], body.get("rule")
        if not name or not isinstance(rule, dict) or len(str(rule)) > 20_000:
            raise HTTPException(400, "name and rule are required")
        return {"id": store.save_screen(udb, user, name, rule, page=page)}

    @app.delete("/api/screens/{screen_id}")
    def delete_screen(screen_id: int, udb: UserDB = Depends(user_db_factory), user: int = Depends(current_user)):
        if not store.delete_screen(udb, user, screen_id):
            raise HTTPException(404)
        return {"deleted": screen_id}

    if WEB_OUT.exists():
        app.mount("/_next", _ImmutableStatic(directory=WEB_OUT / "_next"), name="next")

        @app.get("/{path:path}", include_in_schema=False)
        def web(path: str):
            if path.startswith("api/"):
                raise HTTPException(404)
            f = (WEB_OUT / path).resolve()
            if WEB_OUT in f.parents and f.is_file():
                return FileResponse(f, headers=_page_cache(f))
            for cand in (WEB_OUT / f"{path}.html", WEB_OUT / path / "index.html"):
                if cand.resolve().is_file() and WEB_OUT in cand.resolve().parents:
                    return FileResponse(cand, headers=_page_cache(cand))
            return FileResponse(WEB_OUT / "index.html", headers=_page_cache(WEB_OUT / "index.html"))

    # Outermost first: cache (answers repeat requests before anything else runs), then the hosted-mode guard,
    # then compression for everything the cache doesn't hold.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(OriginGuard, settings=auth)
    app.add_middleware(ResponseCache, version=app.state.version, allow=CACHEABLE, registry=app.state)
    return app


def _page_cache(f) -> dict:
    # HTML must be re-checked each visit (it names the current JS bundle); other root files can be kept a day.
    return {"cache-control": "no-cache"} if f.suffix == ".html" else {"cache-control": "public, max-age=86400"}


@asynccontextmanager
async def _lifespan(app: FastAPI):
    def prepare():
        udb, mdb = app.state.user_db(), app.state.db()
        try:
            moved = store.import_legacy(mdb, udb)
            if moved and "skipped" not in moved:
                log.warning("Moved saved work into the users database: %s", moved)
            store.purge_expired_sessions(udb)
        except Exception:  # housekeeping must never stop the site from starting
            log.exception("users database housekeeping failed")

    await asyncio.to_thread(prepare)
    task = asyncio.get_running_loop().create_task(warm(app))
    yield
    task.cancel()


async def warm(app: FastAPI) -> None:
    """Compute the busiest answers once in the background, so the first visitor after a start finds them ready."""
    import httpx

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://warm") as c:
            for path in WARM:
                await c.get(path)
    except Exception:
        log.exception("cache warm-up failed")


app = create_app()
