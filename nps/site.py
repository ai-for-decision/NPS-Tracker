"""The hosted website's data, as files: every answer the website asks the API for, so no server is needed.

GitHub Pages serves the website plus these files. A small browser layer (web/lib/hosted/) turns each `/api/...`
request into the matching file; for X-ray and the filtered lists it applies the same rules to these files, and its
answers are checked against the API's in tests (tests/test_site.py, web/lib/hosted/*.test.ts).

Nothing here defines a number. Each file is either the API's own answer (fetched in-process from the same app
`nps serve` runs) or the output of the same helper the API uses (popup_data, moves_data, xray_label).

Layout (all JSON):
  manifest.json                      build time, data date, months per universe
  meta.json screener.json assets.json holdings-schemes.json mf-pending.json scores-options.json
  admin-status.json admin-quarantine.json   recent data runs and held-back files (Admin page, read-only)
  scores/default.json  scores/<cat>/latest.json  scores/<cat>/<month>.json
  tracker/<hex scheme>/<month>.json  the 24-month tracker ending that month (shorter windows are exact slices)
  popup/<hex scheme>/<month>.json    {instrument_id: popup}
  company/<universe>/<n>/<id>.json   n = months shown, capped at the months the universe has
  search/<universe>.json             company-search index (biggest holding first)
  moves/<universe>/index.json        which schemes are loaded each month, scheme names
  moves/<universe>/<month>.json      every move that month, unfiltered, biggest |flow| first
  analytics/<universe>/<month>.json  all funds of the universe that month, with the pairwise matrix
  similar/<hex scheme>/<month>.json  funds ranked by overlap with this one
  holdings/<month>.json              {scheme: {aum, rows: [[instrument, market value]]}}, for comparing two funds
  xray/instruments.json xray/schemes.json xray/caps/<month>.json xray/w/<month>.json   the X-ray's inputs
"""

from __future__ import annotations

import json
import shutil
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import sqlalchemy as sa

COMPANY_WINDOWS = (3, 4, 6, 12)     # the company page's "months shown" choices
UNIVERSES = ("nps", "mf", "all")


def hexkey(scheme_key: str) -> str:
    """File-name-safe id for a scheme key (UTF-8 bytes as hex). web/lib/hosted/files.ts has the same function."""
    return scheme_key.encode("utf-8").hex()


def _d(x) -> date | None:
    return x if isinstance(x, date) or x is None else date.fromisoformat(str(x))


def _dump(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, default=lambda o: o.isoformat()).encode()


class _Writer:
    def __init__(self, root: Path):
        self.root, self.files, self.bytes = root, 0, 0

    def raw(self, rel: str, body: bytes) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        self.files += 1
        self.bytes += len(body)

    def json(self, rel: str, obj) -> None:
        self.raw(rel, _dump(obj))


def build(out: Path, db_url: str | None = None, only: set[str] | None = None, log=print) -> dict:
    """Write the hosted site's data folder `out` (replaced). Returns the manifest."""
    from fastapi.testclient import TestClient

    from nps import config
    from nps.api import refdata
    from nps.api.analytics import in_universe
    from nps.api.app import create_app
    from nps.api.exposure import _search_index, xray_label
    from nps.api.holdings import moves_data, popup_data
    from nps.db import DB

    want = (lambda part: only is None or part in only)
    url = db_url or config.DATABASE_URL
    db = DB(url)
    t = db.t
    tmp = out.with_name(out.name + ".building")
    shutil.rmtree(tmp, ignore_errors=True)
    w = _Writer(tmp)
    started = time.time()

    import tempfile

    from nps.auth import AuthSettings
    from nps.db import UserDB

    # A throwaway users database: the export reads market data only and must never touch anyone's saved work.
    udir = tempfile.mkdtemp(prefix="nps-site-users-")
    udb = UserDB(f"sqlite:///{udir}/users.db")
    app = create_app(db_factory=lambda: db, user_db_factory=lambda: udb, auth=AuthSettings(mode="local"))
    with TestClient(app) as client, db.engine.connect() as c:
        def api(path: str, **params) -> bytes:
            r = client.get(path, params={k: v for k, v in params.items() if v is not None})
            if r.status_code != 200:
                raise RuntimeError(f"{path} {params}: HTTP {r.status_code} {r.text[:200]}")
            return r.content

        version = app.state.version()
        sm = [(x.scheme_key, _d(x.month)) for x in c.execute(sa.select(t.scheme_month.c.scheme_key, t.scheme_month.c.month))]
        months_of: dict[str, list[date]] = defaultdict(list)
        for k, mo in sm:
            months_of[k].append(mo)
        for k in months_of:
            months_of[k].sort()
        uni_months = {u: sorted({mo for k, mo in sm if in_universe(k, u)}) for u in UNIVERSES}

        if want("basic"):
            log("basic pages")
            for rel, path in [("meta.json", "/api/meta"), ("screener.json", "/api/screener"), ("assets.json", "/api/assets"),
                              ("holdings-schemes.json", "/api/holdings/schemes"), ("scores-options.json", "/api/scores/options")]:
                w.raw(rel, api(path))
            pending = json.loads(api("/api/mf/pending"))
            pending.pop("inbox", None)  # a folder on the operator's Mac: meaningless on the public site
            w.json("mf-pending.json", pending)
            w.raw("scores/default.json", api("/api/scores"))
            # the Admin page's read-only view of the data runs and held-back files (no people, no paths)
            st = json.loads(api("/api/admin/status"))
            w.json("admin-status.json", {k: st[k] for k in ("runs", "open_quarantine", "data_version")})
            w.raw("admin-quarantine.json", api("/api/admin/quarantine"))
            for o in json.loads(api("/api/scores/options")):
                w.raw(f"scores/{o['category']}/latest.json", api("/api/scores", category=o["category"]))
                for mo in o["months"]:
                    w.raw(f"scores/{o['category']}/{mo}.json", api("/api/scores", category=o["category"], month=mo))

        if want("tracker"):
            log(f"tracker: {len(sm)} scheme-months")
            for k, mo in sorted(sm):
                w.raw(f"tracker/{hexkey(k)}/{mo.isoformat()}.json", api("/api/tracker", scheme=k, months=24, month=mo.isoformat()))

        if want("popup"):
            log("popups")
            m = t.mart_holding_change
            for k, mo in sorted(sm):
                ids = [x for (x,) in c.execute(sa.select(m.c.instrument_id).where(m.c.scheme_key == k, m.c.month == mo)
                                               .order_by(m.c.instrument_id))]
                bundle = {}
                for i in ids:
                    p = popup_data(c, t, k, mo, i)
                    for s in ("source", "prev_source"):
                        if p and p.get(s):
                            p[s].pop("local_file", None)  # a path on the operator's Mac
                    bundle[str(i)] = p
                w.json(f"popup/{hexkey(k)}/{mo.isoformat()}.json", bundle)

        if want("company"):
            m = t.mart_holding_change
            # every security any fund holds, in both universes (a page for a share no NPS fund holds is a valid,
            # empty answer, and the search can lead there from the other universe)
            held_any = {i for (i,) in c.execute(sa.select(m.c.instrument_id).distinct())}
            held = {"nps": held_any, "mf": held_any}
            for u in ("nps", "mf"):
                windows = sorted({min(n, len(uni_months[u])) for n in COMPANY_WINDOWS if uni_months[u]})
                log(f"company {u}: {len(held[u])} securities x windows {windows}")
                for i in sorted(held[u]):
                    for n in windows:
                        w.raw(f"company/{u}/{n}/{i}.json", api(f"/api/company/{i}", months=n, universe=u))

        if want("search"):
            log("search")
            for u in UNIVERSES:
                w.json(f"search/{u}.json", _search_index(db, version, u))

        if want("moves"):
            log("moves")
            names = {x.scheme_key: {"pf": x.short_name or x.name, "family": x.family} for x in c.execute(
                sa.select(t.scheme.c.scheme_key, t.scheme.c.family, t.pension_fund.c.short_name, t.pension_fund.c.name)
                .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))}
            for u in UNIVERSES:
                by = defaultdict(list)
                for k, mo in sorted(sm):
                    if in_universe(k, u):
                        by[mo.isoformat()].append(k)
                w.json(f"moves/{u}/index.json", {"by_month": by, "names": {k: names.get(k) for k in sorted({k for k, _ in sm if in_universe(k, u)})}})
                for mo in uni_months[u]:
                    w.json(f"moves/{u}/{mo.isoformat()}.json", moves_data(c, t, mo, None, u, "", "all", "", 0.0))

        if want("analytics"):
            log("analytics")
            for u in UNIVERSES:
                for mo in uni_months[u]:
                    w.raw(f"analytics/{u}/{mo.isoformat()}.json", api("/api/analytics", universe=u, month=mo.isoformat()))

        if want("similar"):
            log("similar funds")
            for k, mo in sorted(sm):
                w.raw(f"similar/{hexkey(k)}/{mo.isoformat()}.json", api("/api/overlap/similar", scheme=k, month=mo.isoformat()))

        if want("xray"):
            log("x-ray inputs")
            from nps import assets
            from nps.api.exposure import _family, _label, _pf

            insts = refdata.instruments(db, version)
            meta = refdata.scheme_meta(db, version)
            book = refdata.sector_book(db, version)
            w.json("xray/instruments.json", {str(i): {**xray_label(x, i, book), "asset_type": x.asset_type} for i, x in sorted(insts.items())})
            w.json("xray/schemes.json", {k: {"pf": _pf(meta, insts, k), "family": _family(meta, insts, k), "label": _label(meta, k),
                                             "known": k in meta, "short_name": meta[k].short_name if k in meta else None,
                                             "asset": assets.asset_of_scheme(k),
                                             "months": [mo.isoformat() for mo in months_of.get(k, [])]}
                                         for k in sorted(set(meta) | set(months_of))})
            m = t.mart_holding_change
            for mo in uni_months["all"]:
                period, caps = refdata.cap_classes(db, version, mo)
                w.json(f"xray/caps/{mo.isoformat()}.json", {"period": period, "caps": caps})
                rows = c.execute(sa.select(m.c.scheme_key, m.c.instrument_id, m.c.w_e6).where(m.c.month == mo)
                                 .order_by(m.c.scheme_key, m.c.instrument_id)).all()
                by_s = defaultdict(list)
                for x in rows:
                    if x.w_e6:  # same filter as the API: a zero weight is not a holding
                        by_s[x.scheme_key].append([x.instrument_id, x.w_e6])
                w.json(f"xray/w/{mo.isoformat()}.json", by_s)

        if want("holdings"):
            log("holdings for comparing two funds")
            h = t.holding
            for mo in uni_months["all"]:
                aum = {x.scheme_key: x.aum_paise for x in c.execute(sa.select(t.scheme_month).where(t.scheme_month.c.month == mo))}
                by_s = {k: {"aum": v, "rows": []} for k, v in sorted(aum.items())}
                # same rows and order as the API's loader (nps/api/analytics.py _load): primary-key order
                for x in c.execute(sa.select(h.c.scheme_key, h.c.instrument_id, h.c.market_value_paise).where(h.c.month == mo)
                                   .order_by(h.c.scheme_key, h.c.instrument_id, h.c.leg)):
                    if x.scheme_key in by_s:
                        by_s[x.scheme_key]["rows"].append([x.instrument_id, x.market_value_paise])
                w.json(f"holdings/{mo.isoformat()}.json", by_s)

        meta_doc = json.loads(api("/api/meta"))
        manifest = {
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "data_as_of": meta_doc.get("data_as_of"),
            "holdings_months": {u: [mo.isoformat() for mo in uni_months[u]] for u in UNIVERSES},
            "company_windows": list(COMPANY_WINDOWS),
            "files": w.files + 1,
        }
        w.json("manifest.json", manifest)

    shutil.rmtree(udir, ignore_errors=True)
    if only is not None and out.exists():  # a partial build updates just those parts of an existing folder
        for part in tmp.iterdir():
            dst = out / part.name
            if part.is_dir():
                shutil.rmtree(dst, ignore_errors=True)
                shutil.move(str(part), str(dst))
            else:
                shutil.copy2(part, dst)
        shutil.rmtree(tmp)
    else:
        if out.exists():
            shutil.rmtree(out)
        tmp.rename(out)
    manifest["bytes"] = w.bytes
    manifest["seconds"] = round(time.time() - started, 1)
    log(f"wrote {w.files} files, {w.bytes / 1e6:.1f} MB in {manifest['seconds']} s -> {out}")
    return manifest
