"""Reference data that many requests need (instrument master, scheme names, which months are loaded, sector and
market-cap lookups), loaded once per data version instead of once per request. See cache.memo."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

import sqlalchemy as sa

from nps.api.cache import memo
from nps.compute.sectors import SectorBook
from nps.db import DB
from nps.sources.amfi_mcap import class_for_month


def _d(x):
    return x if isinstance(x, date) or x is None else date.fromisoformat(str(x))


def instruments(db: DB, version: str) -> dict:
    def build():
        with db.engine.connect() as c:
            return {x.instrument_id: x for x in c.execute(sa.select(db.t.instrument))}
    return memo("instruments", version, build, db.url)


def scheme_meta(db: DB, version: str) -> dict:
    def build():
        t = db.t
        with db.engine.connect() as c:
            return {x.scheme_key: x for x in c.execute(
                sa.select(t.scheme.c.scheme_key, t.scheme.c.family, t.pension_fund.c.short_name, t.pension_fund.c.name)
                .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))}
    return memo("scheme_meta", version, build, db.url)


def loaded_months(db: DB, version: str) -> dict[date, frozenset[str]]:
    """{month: schemes whose holdings are loaded for it}."""
    def build():
        out = defaultdict(set)
        with db.engine.connect() as c:
            for x in c.execute(sa.select(db.t.scheme_month.c.scheme_key, db.t.scheme_month.c.month)):
                out[_d(x.month)].add(x.scheme_key)
        return {k: frozenset(v) for k, v in out.items()}
    return memo("loaded_months", version, build, db.url)


def sector_book(db: DB, version: str) -> SectorBook:
    def build():
        with db.engine.connect() as c:
            return SectorBook(c, db.t)
    return memo("sector_book", version, build, db.url)


def cap_classes(db: DB, version: str, month: date):
    def build():
        with db.engine.connect() as c:
            return class_for_month(c, db.t, month)
    return memo("cap_classes", version, build, db.url, month)
