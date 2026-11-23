"""Refresh NPS Trust's published inception dates (weekly). Used for since-inception returns."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa

from nps import raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.sources import npst_returns as R

SOURCE = "npst_returns"


def refresh(db: DB, client: PoliteClient) -> dict:
    cats, _ = R.discover_categories(client)
    t = db.t
    with db.engine.connect() as c:
        variants = c.execute(
            sa.select(t.variant.c.code, t.variant.c.short_label, t.pension_fund.c.short_name, t.pension_fund.c.name)
            .join(t.scheme, t.scheme.c.scheme_key == t.variant.c.scheme_key)
            .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id)).all()
    by_label: dict[str, list] = {}
    for v in variants:
        if v.short_label:
            by_label.setdefault(v.short_label, []).append(v)
    found: dict[str, tuple] = {}
    unmatched, problems = [], []
    for cid, label in cats.items():
        resp = client.get(R.url(cid, "inception"))
        stored = raw_store.store(db, SOURCE, resp)
        try:
            items = R.parse(resp.text, "inception")
        except R.LayoutChanged as e:
            raw_store.quarantine(db, SOURCE, stored.raw_file_id, f"inception layout: {e}")
            problems.append(f"{label}: {e}")
            continue
        for it in items:
            m = [v for v in by_label.get(label, []) if R.pf_matches(it.pf_label, v.short_name, v.name)]
            if len(m) != 1 or it.inception is None:
                unmatched.append(f"{label}/{it.pf_label}")
                continue
            found[m[0].code] = (it.inception, stored.raw_file_id)
    with db.engine.begin() as c:
        for code, (d, raw_id) in found.items():
            row = c.execute(sa.select(t.variant_inception.c.inception_date).where(t.variant_inception.c.code == code)).first()
            vals = dict(inception_date=d, raw_file_id=raw_id, updated_at=datetime.now(timezone.utc))
            if row is None:
                c.execute(t.variant_inception.insert().values(code=code, **vals))
            else:
                c.execute(t.variant_inception.update().where(t.variant_inception.c.code == code).values(**vals))
    return {"inception_dates": len(found), "inception_unmatched": unmatched, "errors": problems}


def stale(db: DB, days: int = 7) -> bool:
    with db.engine.connect() as c:
        last = c.execute(sa.select(sa.func.max(db.t.variant_inception.c.updated_at))).scalar()
    if last is None:
        return True
    if isinstance(last, str):
        last = datetime.fromisoformat(last)
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return last < datetime.now(timezone.utc) - timedelta(days=days)
