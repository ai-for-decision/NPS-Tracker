"""Mutual-fund category tag on scheme (Focused, LM, Flexi, Mid, Small, Innovation, Multi) from sources/mf_universe.yaml.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("scheme") as b:
        b.add_column(sa.Column("category", sa.String(20)))
        b.add_column(sa.Column("display_name", sa.String(160)))


def downgrade() -> None:
    with op.batch_alter_table("scheme") as b:
        b.drop_column("display_name")
        b.drop_column("category")
