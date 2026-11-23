"""AMFI half-yearly large/mid/small-cap classification (point in time).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "market_cap_class",
        sa.Column("period_end", sa.Date, primary_key=True),  # six months ended
        sa.Column("isin", sa.String(12), primary_key=True),
        sa.Column("rank", sa.Integer, nullable=False),
        sa.Column("company", sa.String(200), nullable=False),
        sa.Column("avg_mcap_cr_e2", sa.BigInteger),  # ₹ crore x 100
        sa.Column("category", sa.String(12), nullable=False),  # Large Cap / Mid Cap / Small Cap
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("market_cap_class")
