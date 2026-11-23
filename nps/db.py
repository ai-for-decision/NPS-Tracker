"""Database engine and table access (SQLAlchemy Core). SQLite in v0, Postgres later.

The schema is defined once, in Alembic migrations (db/migrations/versions). Code reads
the tables by reflection, so there is no second copy of the schema to drift.
"""

from __future__ import annotations

import threading
from functools import lru_cache

import sqlalchemy as sa
from sqlalchemy import event

from nps import config


def make_engine(url: str | None = None) -> sa.Engine:
    url = url or config.DATABASE_URL
    if url.startswith("sqlite:///"):
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    engine = sa.create_engine(url, future=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=10000")
            cur.close()

    return engine


def upgrade(url: str | None = None) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(config.ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(config.MIGRATIONS_DIR))
    if url:
        cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


class DB:
    """Engine plus reflected tables: db.t.nav_daily, db.t.variant, ..."""

    def __init__(self, url: str | None = None, migrate: bool = True) -> None:
        self.url = url or config.DATABASE_URL
        if migrate:
            upgrade(self.url)
        self.engine = make_engine(self.url)
        md = sa.MetaData()
        md.reflect(self.engine)
        self.t = _Tables(md)


class _Tables:
    def __init__(self, md: sa.MetaData) -> None:
        self._md = md

    def __getattr__(self, name: str) -> sa.Table:
        try:
            return self._md.tables[name]
        except KeyError:
            raise AttributeError(name) from None


_lock = threading.Lock()


def get_db(url: str | None = None) -> DB:
    """One DB per URL per process. Thread-safe: migrations must never run concurrently."""
    with _lock:
        return _get_db(url)


@lru_cache(maxsize=4)
def _get_db(url: str | None) -> DB:
    return DB(url)
