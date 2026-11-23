"""MSF schemes as listed by NPS Trust ("MSF Asset Allocation List"), with their mapped variants.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "msf_scheme",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("pf_label", sa.String(40), nullable=False),
        sa.Column("scheme_label", sa.String(120), nullable=False),
        sa.Column("equity_band", sa.String(60)),
        sa.Column("fixed_income_band", sa.String(120)),
        sa.Column("alternate_band", sa.String(60)),
        sa.Column("short_term_band", sa.String(60)),
        sa.Column("aum_text", sa.String(40)),
        sa.Column("equity_min", sa.Integer),
        sa.Column("equity_max", sa.Integer),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("as_on_text", sa.String(60)),
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id")),
        sa.UniqueConstraint("pf_label", "scheme_label"),
    )
    op.create_table(
        "msf_variant",
        sa.Column("msf_id", sa.Integer, sa.ForeignKey("msf_scheme.id"), primary_key=True),
        sa.Column("code", sa.String(10), sa.ForeignKey("variant.code"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("msf_variant")
    op.drop_table("msf_scheme")
