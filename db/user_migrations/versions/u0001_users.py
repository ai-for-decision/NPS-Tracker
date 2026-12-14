"""Users database: accounts, sessions, saved work, admin history.

Revision ID: u0001
Revises:
Create Date: 2026-12-14

Market data (schemes, holdings, NAVs) is referenced only by stable keys (scheme_key, instrument id, ISIN, coin id)
kept inside the saved JSON or key columns, never by foreign keys: the market database is replaced on every data
refresh and may be a different server.
"""
from alembic import op
import sqlalchemy as sa

revision = "u0001"
down_revision = None
branch_labels = None
depends_on = None


def _ts(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=nullable)


def _owner() -> sa.Column:
    return sa.Column("user_id", sa.Integer, sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("google_sub", sa.String(64), nullable=True, unique=True),   # Google's stable account id
        sa.Column("email", sa.String(255), nullable=True, unique=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("picture", sa.String(500), nullable=True),
        sa.Column("role", sa.String(10), nullable=False, server_default="member"),
        sa.Column("disabled", sa.Boolean, nullable=False, server_default=sa.false()),
        _ts("created_at"),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role in ('member', 'editor', 'admin')", name="ck_app_user_role"),
    )
    op.create_table(
        "user_session",
        sa.Column("token_hash", sa.String(64), primary_key=True),             # sha256 of the cookie; the cookie itself is never stored
        _owner(),
        _ts("created_at"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_agent", sa.String(200), nullable=True),
    )
    op.create_table(
        "portfolio",
        sa.Column("id", sa.Integer, primary_key=True),
        _owner(),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("input_json", sa.Text, nullable=False),
        _ts("created_at"), _ts("updated_at"),
        sa.UniqueConstraint("user_id", "name", name="uq_portfolio_user_name"),
    )
    op.create_table(
        "saved_screen",
        sa.Column("id", sa.Integer, primary_key=True),
        _owner(),
        sa.Column("page", sa.String(40), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("rule_json", sa.Text, nullable=False),
        _ts("created_at"), _ts("updated_at"),
        sa.UniqueConstraint("user_id", "page", "name", name="uq_screen_user_page_name"),
    )
    op.create_table(
        "watchlist",
        sa.Column("id", sa.Integer, primary_key=True),
        _owner(),
        sa.Column("name", sa.String(100), nullable=False),
        _ts("created_at"),
        sa.UniqueConstraint("user_id", "name", name="uq_watchlist_user_name"),
    )
    op.create_table(
        "watchlist_item",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("watchlist_id", sa.Integer, sa.ForeignKey("watchlist.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("asset_class", sa.String(20), nullable=False),               # see nps/assets.py: nps, mf, stock, crypto...
        sa.Column("item_key", sa.String(120), nullable=False),
        _ts("added_at"),
        sa.UniqueConstraint("watchlist_id", "asset_class", "item_key", name="uq_watchlist_item"),
    )
    op.create_table(
        "alert_subscription",
        sa.Column("id", sa.Integer, primary_key=True),
        _owner(),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("params_json", sa.Text, nullable=False),
        sa.Column("channel", sa.String(20), nullable=False, server_default="email"),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        _ts("created_at"),
    )
    op.create_table(
        "audit_log",                                                            # every admin/editor change, with undo
        sa.Column("id", sa.Integer, primary_key=True),
        _ts("at"),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("target_type", sa.String(30), nullable=False),
        sa.Column("target_id", sa.String(120), nullable=False),
        sa.Column("before_json", sa.Text, nullable=True),
        sa.Column("after_json", sa.Text, nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("undone_by", sa.Integer, sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_table(
        "user_meta",                                                            # one-off markers (e.g. legacy import done)
        sa.Column("key", sa.String(60), primary_key=True),
        sa.Column("value", sa.Text, nullable=False),
    )
    app_user = sa.table("app_user", sa.column("id", sa.Integer), sa.column("name", sa.String), sa.column("role", sa.String))
    # User 1 = the operator on their own computer (no sign-in in local mode). It can never sign in on a server.
    op.bulk_insert(app_user, [{"id": 1, "name": "local", "role": "admin"}])


def downgrade() -> None:
    for t in ["user_meta", "audit_log", "alert_subscription", "watchlist_item", "watchlist", "saved_screen",
              "portfolio", "user_session", "app_user"]:
        op.drop_table(t)
