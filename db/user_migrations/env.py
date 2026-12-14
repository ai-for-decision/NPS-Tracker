"""Alembic environment for the USERS database (accounts, sessions, saved work, admin history).

Separate from db/migrations (market data). Its own version table, so the two chains never collide even if they
are ever pointed at one Postgres database with different schemas.
"""
from alembic import context

from nps.db import make_engine

VERSION_TABLE = "alembic_version_users"


def run_migrations_online() -> None:
    connectable = context.config.attributes.get("connection")
    opts = dict(target_metadata=None, render_as_batch=True, version_table=VERSION_TABLE)
    if connectable is not None:
        context.configure(connection=connectable, **opts)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = make_engine(context.config.get_main_option("sqlalchemy.url") or None)
    with engine.connect() as conn:
        context.configure(connection=conn, **opts)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
