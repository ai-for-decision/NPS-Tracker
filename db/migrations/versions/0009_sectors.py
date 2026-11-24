"""Nifty sector reference data, taken from mutual-fund monthly disclosures (NSE blocks automated clients).

- index_member: constituents of a Nifty sector index as held by an ETF / index fund tracking it, at month-end.
- security_industry: SEBI's uniform industry for an ISIN, as written in MF portfolio disclosures.
- reference_file_done: raw files already scanned, so a run reads each file once.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "index_member",
        sa.Column("index_name", sa.String(60), primary_key=True),
        sa.Column("as_of", sa.Date, primary_key=True),
        sa.Column("isin", sa.String(12), primary_key=True),
        sa.Column("company", sa.String(200), nullable=False),
        sa.Column("weight_e6", sa.BigInteger),  # % of the tracking fund x 1e6
        sa.Column("source_scheme", sa.String(200), nullable=False),
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), nullable=False),
    )
    op.create_table(
        "security_industry",
        sa.Column("isin", sa.String(12), primary_key=True),
        sa.Column("industry", sa.String(120), nullable=False),
        sa.Column("as_of", sa.Date, nullable=False),
        sa.Column("sources", sa.Integer, nullable=False),  # how many disclosures (sheets) gave this industry that month
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), nullable=False),
    )
    op.create_table(
        "reference_file_done",
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), primary_key=True),
        sa.Column("job", sa.String(40), primary_key=True),
        sa.Column("sheets", sa.Integer, nullable=False),
        sa.Column("done_at", sa.DateTime, server_default=sa.func.current_timestamp(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("reference_file_done")
    op.drop_table("security_industry")
    op.drop_table("index_member")
