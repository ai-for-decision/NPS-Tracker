"""NAV jobs: refresh variant master, load daily NAV, backfill history. Idempotent."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import httpx
import sqlalchemy as sa

from nps import raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.normalise.variants import classify
from nps.parsers import npst_nav
from nps.sources import npst

log = logging.getLogger(__name__)
SOURCE = "npst_nav"


@dataclass
class LoadResult:
    raw_file_id: int | None = None
    layout: str | None = None
    rows: int = 0
    inserted: int = 0
    conflicts: int = 0
    links: int = 0
    quarantined: str | None = None
    max_date: date | None = None


@dataclass
class JobSummary:
    files: int = 0
    inserted: int = 0
    conflicts: int = 0
    quarantined: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    latest_date: date | None = None

    def add(self, r: LoadResult) -> None:
        self.files += 1
        self.inserted += r.inserted
        self.conflicts += r.conflicts
        if r.quarantined:
            self.quarantined.append(r.quarantined)
        if r.max_date and (self.latest_date is None or r.max_date > self.latest_date):
            self.latest_date = r.max_date


# ------------------------------------------------------------------ master data
def refresh_variants(db: DB, client: PoliteClient, pfms: dict[str, str]) -> int:
    """Pull NPS Trust's clean labels for every PFM and sector; upsert schemes and variants."""
    labels: dict[str, tuple[str, str, str]] = {}  # code -> (pfm, label, sector)
    for pfm_id in pfms:
        for sector in npst.SECTORS:
            resp = client.get(npst.variant_labels_url(pfm_id, sector))
            resp.raise_for_status()
            raw_store.store(db, "npst_labels", resp)
            for code, label in npst.parse_variant_labels(resp.text).items():
                if code[2:5] != pfm_id[3:]:
                    continue  # never attach another PF's code
                labels[code] = (pfm_id, label, sector)
    t = db.t
    with db.engine.begin() as conn:
        for pfm_id, short in pfms.items():
            _upsert_pf(conn, t, pfm_id, None, short)
        for code, (pfm_id, label, sector) in labels.items():
            existing = conn.execute(sa.select(t.variant.c.published_name).where(t.variant.c.code == code)).scalar()
            _upsert_variant(conn, t, code, pfm_id, existing or label, label, sector)
    return len(labels)


def _upsert_pf(conn, t, pfm_id: str, name: str | None, short: str | None = None) -> None:
    row = conn.execute(sa.select(t.pension_fund).where(t.pension_fund.c.pfm_id == pfm_id)).first()
    if row is None:
        conn.execute(t.pension_fund.insert().values(pfm_id=pfm_id, name=name or short or pfm_id, short_name=short))
        return
    vals = {}
    if name and (row.name == row.short_name or row.name == pfm_id):
        vals["name"] = name
    if short and not row.short_name:
        vals["short_name"] = short
    if vals:
        conn.execute(t.pension_fund.update().where(t.pension_fund.c.pfm_id == pfm_id).values(**vals))


def _upsert_variant(conn, t, code, pfm_id, published_name, short_label=None, sector=None) -> None:
    row = conn.execute(sa.select(t.variant).where(t.variant.c.code == code)).first()
    label = short_label if short_label is not None else (row.short_label if row else None)
    c = classify(label, published_name)
    scheme_key = f"{pfm_id}:{c.family}"
    if conn.execute(sa.select(t.scheme.c.scheme_key).where(t.scheme.c.scheme_key == scheme_key)).first() is None:
        conn.execute(t.scheme.insert().values(scheme_key=scheme_key, pfm_id=pfm_id, family=c.family,
                                              asset_class=c.asset_class, tier=c.tier))
    vals = dict(scheme_key=scheme_key, plan=c.plan, short_label=label, published_name=published_name,
                sector=sector if sector is not None else (row.sector if row else None), classified=c.classified)
    if row is None:
        conn.execute(t.variant.insert().values(code=code, **vals))
    else:
        conn.execute(t.variant.update().where(t.variant.c.code == code).values(**vals))


# ------------------------------------------------------------------ loading
def load(db: DB, stored: raw_store.Stored, requested_code: str | None = None) -> LoadResult:
    res = LoadResult(raw_file_id=stored.raw_file_id)
    try:
        layout, rows = npst_nav.parse(stored.content)
    except (npst_nav.LayoutUnknown, npst_nav.BadRow) as e:
        reason = f"{type(e).__name__}: {e}"
        raw_store.quarantine(db, SOURCE, stored.raw_file_id, reason)
        res.quarantined = f"{stored.path.name}: {reason}"
        return res
    res.layout, res.rows = layout, len(rows)
    if not rows:
        return res
    t = db.t
    with db.engine.begin() as conn:
        latest_name: dict[str, tuple[date, str, str, str]] = {}
        for r in rows:
            cur = latest_name.get(r.code)
            if cur is None or r.nav_date > cur[0]:
                latest_name[r.code] = (r.nav_date, r.pfm_id, r.pfm_name, r.scheme_name)
        for code, (_, pfm_id, pfm_name, sname) in latest_name.items():
            _upsert_pf(conn, t, pfm_id, pfm_name)
            if conn.execute(sa.select(t.variant.c.code).where(t.variant.c.code == code)).first() is None:
                _upsert_variant(conn, t, code, pfm_id, sname)
            else:
                conn.execute(t.variant.update().where(t.variant.c.code == code).values(published_name=sname))
        codes = list(latest_name)
        existing: dict[tuple[str, date], int] = {}
        for i in range(0, len(codes), 200):
            q = sa.select(t.nav_daily.c.code, t.nav_daily.c.nav_date, t.nav_daily.c.nav_e6).where(
                t.nav_daily.c.code.in_(codes[i:i + 200]))
            existing.update({(c, d): v for c, d, v in conn.execute(q)})
        new_rows, conflicts, seen = [], [], set()
        for r in rows:
            key = (r.code, r.nav_date)
            if key in seen:
                continue
            seen.add(key)
            stored_v = existing.get(key)
            if stored_v is None:
                new_rows.append(dict(code=r.code, nav_date=r.nav_date, nav_e6=r.nav_e6, raw_file_id=stored.raw_file_id))
            elif stored_v != r.nav_e6:
                conflicts.append(dict(code=r.code, nav_date=r.nav_date, stored_e6=stored_v, new_e6=r.nav_e6,
                                      raw_file_id=stored.raw_file_id))
        for i in range(0, len(new_rows), 5000):
            conn.execute(t.nav_daily.insert(), new_rows[i:i + 5000])
        for c in conflicts:
            dup = conn.execute(sa.select(t.nav_conflict.c.id).where(
                t.nav_conflict.c.code == c["code"], t.nav_conflict.c.nav_date == c["nav_date"],
                t.nav_conflict.c.new_e6 == c["new_e6"], t.nav_conflict.c.raw_file_id == c["raw_file_id"])).first()
            if not dup:
                conn.execute(t.nav_conflict.insert().values(**c))
        res.inserted, res.conflicts = len(new_rows), len(conflicts)
        res.max_date = max(r.nav_date for r in rows)
        if layout == "history" and requested_code:
            res.links = _record_link(conn, t, rows, requested_code, stored.raw_file_id)
    return res


def _record_link(conn, t, rows, code: str, raw_file_id: int) -> int:
    """If the history file for `code` starts with another code's rows that all end before
    `code`'s first date, NPS Trust has joined a predecessor series. Record that, as published."""
    own = [r.nav_date for r in rows if r.code == code]
    if not own:
        return 0
    first = min(own)
    others = {r.code for r in rows if r.code != code}
    if len(others) != 1:
        return 0
    pred = others.pop()
    if any(r.nav_date >= first for r in rows if r.code == pred):
        return 0
    if conn.execute(sa.select(t.variant_link.c.code).where(t.variant_link.c.code == code)).first():
        return 0
    conn.execute(t.variant_link.insert().values(code=code, predecessor_code=pred, link_date=first,
                                                evidence_raw_file_id=raw_file_id))
    return 1


# ------------------------------------------------------------------ fetching
def _fetch_and_load(db: DB, client: PoliteClient, url: str, requested_code: str | None = None) -> LoadResult:
    try:
        resp = client.get(url)
    except httpx.HTTPError as e:
        raw_store.log_failure(db, SOURCE, url, None, f"{type(e).__name__}: {e}")
        raise
    if resp.status_code != 200:
        raw_store.log_failure(db, SOURCE, url, resp.status_code, f"HTTP {resp.status_code}")
        raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
    stored = raw_store.store(db, SOURCE, resp)
    return load(db, stored, requested_code)


def run_daily(db: DB, client: PoliteClient, gap_fill: bool = True) -> JobSummary:
    summary = JobSummary()
    found = npst.discover(client)
    if _labels_stale(db):
        refresh_variants(db, client, found["pfms"])
    summary.add(_fetch_and_load(db, client, found["daily_url"]))
    if gap_fill and summary.latest_date:
        for code, pfm_id, last in _gapped_codes(db, summary.latest_date):
            if _fetched_recently(db, f"%navsubdataxls={code}%"):
                continue
            url = npst.history_url(found["history_url"], pfm_id, code, last + timedelta(days=1), summary.latest_date)
            try:
                summary.add(_fetch_and_load(db, client, url, code))
            except httpx.HTTPError as e:
                summary.errors.append(f"{code}: {e}")
    return summary


def run_backfill(db: DB, client: PoliteClient, since: date | None = None, codes: list[str] | None = None,
                 progress=None) -> JobSummary:
    summary = JobSummary()
    found = npst.discover(client)
    refresh_variants(db, client, found["pfms"])
    t = db.t
    with db.engine.connect() as conn:
        q = sa.select(t.variant.c.code, t.scheme.c.pfm_id).join(t.scheme).order_by(t.variant.c.code)
        todo = [(c, p) for c, p in conn.execute(q) if codes is None or c in codes]
    for i, (code, pfm_id) in enumerate(todo, 1):
        url = npst.history_url(found["history_url"], pfm_id, code, since, date.today() if since else None)
        if progress:
            progress(i, len(todo), code)
        try:
            summary.add(_fetch_and_load(db, client, url, code))
        except httpx.HTTPError as e:
            summary.errors.append(f"{code}: {e}")
    return summary


def _labels_stale(db: DB, days: int = 7) -> bool:
    with db.engine.connect() as conn:
        n = conn.execute(sa.select(sa.func.count()).select_from(db.t.variant).where(db.t.variant.c.short_label.is_not(None))).scalar()
        if not n:
            return True
        last = conn.execute(sa.select(sa.func.max(db.t.fetch_log.c.fetched_at)).where(
            db.t.fetch_log.c.url.like("%autogetdata%"))).scalar()
    return last is None or _aware(last) < datetime.now(timezone.utc) - timedelta(days=days)


def _gapped_codes(db: DB, latest: date) -> list[tuple[str, str, date]]:
    t = db.t
    with db.engine.connect() as conn:
        q = (sa.select(t.nav_daily.c.code, t.scheme.c.pfm_id, sa.func.max(t.nav_daily.c.nav_date))
             .join(t.variant, t.variant.c.code == t.nav_daily.c.code).join(t.scheme)
             .group_by(t.nav_daily.c.code, t.scheme.c.pfm_id))
        rows = conn.execute(q).all()
    out = []
    for code, pfm, last in rows:
        last = last if isinstance(last, date) else date.fromisoformat(str(last))
        # any weekday strictly between last stored NAV and the latest published day is a gap
        d, gap = last + timedelta(days=1), False
        while d < latest:
            if d.weekday() < 5:
                gap = True
                break
            d += timedelta(days=1)
        if gap:
            out.append((code, pfm, last))
    return out


def _fetched_recently(db: DB, url_like: str, hours: int = 20) -> bool:
    with db.engine.connect() as conn:
        last = conn.execute(sa.select(sa.func.max(db.t.fetch_log.c.fetched_at)).where(
            db.t.fetch_log.c.url.like(url_like))).scalar()
    return last is not None and _aware(last) > datetime.now(timezone.utc) - timedelta(hours=hours)


def _aware(ts) -> datetime:
    if isinstance(ts, str):
        ts = datetime.fromisoformat(ts)
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
