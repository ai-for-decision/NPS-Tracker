"""Inception dates as published by NPS Trust (used for since-inception returns).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "variant_inception",
        sa.Column("code", sa.String(10), sa.ForeignKey("variant.code"), primary_key=True),
        sa.Column("inception_date", sa.Date, nullable=False),
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("variant_inception")
