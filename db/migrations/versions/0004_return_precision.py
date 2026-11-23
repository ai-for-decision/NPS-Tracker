"""Store returns as % x 1e6 (was x 1e4) so display rounding happens once, from near-exact values.

The mart is derived data: it is dropped and recreated, then rebuilt by the next compute.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _table(ret_col: str) -> None:
    op.create_table(
        "mart_variant_return",
        sa.Column("as_of", sa.Date, primary_key=True),
        sa.Column("code", sa.String(10), primary_key=True),
        sa.Column("period", sa.String(4), primary_key=True),
        sa.Column("start_date", sa.Date),
        sa.Column("start_nav_e6", sa.BigInteger),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("end_nav_e6", sa.BigInteger, nullable=False),
        sa.Column(ret_col, sa.BigInteger),
        sa.Column("method", sa.String(6)),
        sa.Column("uses_link", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("category", sa.String(120)),
        sa.Column("rank", sa.Integer),
        sa.Column("rank_of", sa.Integer),
        sa.Column("note", sa.String(200)),
    )


def upgrade() -> None:
    op.drop_table("mart_variant_return")
    _table("ret_e6")


def downgrade() -> None:
    op.drop_table("mart_variant_return")
    _table("ret_e4")
