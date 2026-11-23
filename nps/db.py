"""Database engine and schema (SQLAlchemy Core). Portable: SQLite in v0, Postgres later.

Schema changes go through Alembic (db/migrations). This metadata is the single
source of truth that migrations are written against.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import event

from nps import config

metadata = sa.MetaData()


def _ts(name: str, **kw):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), **kw)


# --- multi-user tables (CLAUDE.md section 5). v0 has one seeded user id=1. ---
app_user = sa.Table(
    "app_user", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String(100), nullable=False, unique=True),
    sa.Column("email", sa.String(255), nullable=True, unique=True),
    _ts("created_at", nullable=False),
)

watchlist = sa.Table(
    "watchlist", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("app_user.id"), nullable=False, index=True),
    sa.Column("name", sa.String(100), nullable=False),
    _ts("created_at", nullable=False),
    sa.UniqueConstraint("user_id", "name"),
)

watchlist_item = sa.Table(
    "watchlist_item", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("watchlist_id", sa.Integer, sa.ForeignKey("watchlist.id", ondelete="CASCADE"), nullable=False, index=True),
    sa.Column("item_type", sa.String(20), nullable=False),  # scheme | variant | instrument
    sa.Column("item_key", sa.String(64), nullable=False),
    _ts("added_at", nullable=False),
    sa.UniqueConstraint("watchlist_id", "item_type", "item_key"),
)

saved_screen = sa.Table(
    "saved_screen", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("app_user.id"), nullable=False, index=True),
    sa.Column("name", sa.String(100), nullable=False),
    sa.Column("page", sa.String(40), nullable=False),  # screener | tracker | ...
    sa.Column("rule_json", sa.Text, nullable=False),
    _ts("created_at", nullable=False),
    _ts("updated_at", nullable=False),
)

portfolio = sa.Table(
    "portfolio", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("app_user.id"), nullable=False, index=True),
    sa.Column("name", sa.String(100), nullable=False),
    sa.Column("input_json", sa.Text, nullable=False),  # look-through input
    _ts("created_at", nullable=False),
    _ts("updated_at", nullable=False),
)

alert_subscription = sa.Table(
    "alert_subscription", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("app_user.id"), nullable=False, index=True),
    sa.Column("kind", sa.String(40), nullable=False),
    sa.Column("params_json", sa.Text, nullable=False),
    sa.Column("channel", sa.String(20), nullable=False, server_default="desktop"),
    sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
    _ts("created_at", nullable=False),
)

# --- operations ---
run_log = sa.Table(
    "run_log", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("job", sa.String(40), nullable=False, index=True),
    _ts("started_at", nullable=False),
    sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("status", sa.String(20), nullable=False),  # running | ok | failed | partial
    sa.Column("detail", sa.Text, nullable=True),
)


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
            cur.close()

    return engine
