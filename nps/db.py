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
            # Speed: in WAL mode NORMAL is still crash-safe (a power cut can lose only the last commit, never corrupt).
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA cache_size=-32768")      # 32 MB page cache per connection
            cur.execute("PRAGMA mmap_size=268435456")    # read the file through memory mapping (up to 256 MB)
            cur.execute("PRAGMA temp_store=MEMORY")
            cur.close()

    return engine


def upgrade(url: str | None = None, migrations_dir=None) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(config.ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(migrations_dir or config.MIGRATIONS_DIR))
    if url:
        cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


class DB:
    """Engine plus reflected tables: db.t.nav_daily, db.t.variant, ..."""

    migrations_dir = None  # None = market migrations (db/migrations)

    def __init__(self, url: str | None = None, migrate: bool = True) -> None:
        self.url = url or self.default_url()
        if migrate:
            upgrade(self.url, self.migrations_dir)
        self.engine = make_engine(self.url)
        md = sa.MetaData()
        md.reflect(self.engine)
        self.t = _Tables(md)

    @staticmethod
    def default_url() -> str:
        return config.DATABASE_URL


class UserDB(DB):
    """The users' database: accounts, sessions, saved portfolios/screens/watchlists, admin history.

    Kept apart from market data so a data refresh (which may replace nps.db wholesale) never touches saved work.
    """

    migrations_dir = config.USER_MIGRATIONS_DIR

    @staticmethod
    def default_url() -> str:
        if config.USER_DATABASE_URL == config.DATABASE_URL:
            raise RuntimeError("USER_DATABASE_URL must point to a different database from DATABASE_URL")
        return config.USER_DATABASE_URL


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


def get_user_db(url: str | None = None) -> UserDB:
    with _lock:
        return _get_user_db(url)


@lru_cache(maxsize=4)
def _get_user_db(url: str | None) -> UserDB:
    return UserDB(url)
