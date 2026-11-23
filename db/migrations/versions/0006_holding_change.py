"""mart_holding_change: one row per scheme x month x instrument (including exits), rules C1-C5.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mart_holding_change",
        sa.Column("scheme_key", sa.String(80), primary_key=True),
        sa.Column("month", sa.Date, primary_key=True),
        sa.Column("instrument_id", sa.Integer, primary_key=True),
        sa.Column("leg", sa.String(10), primary_key=True),
        sa.Column("prev_month", sa.Date),  # NULL = previous calendar month not loaded
        sa.Column("q_e3", sa.BigInteger),
        sa.Column("q_prev_e3", sa.BigInteger),  # after corporate-action adjustment
        sa.Column("v_paise", sa.BigInteger, nullable=False),
        sa.Column("v_prev_paise", sa.BigInteger),
        sa.Column("price_e4", sa.BigInteger),  # rupees x 1e4, month-end
        sa.Column("price_prev_e4", sa.BigInteger),
        sa.Column("price_source", sa.String(60)),  # file | other_pf:<pf> | estimated_prev
        sa.Column("w_e6", sa.BigInteger, nullable=False),  # % of AUM x 1e6 (value / AUM)
        sa.Column("w_prev_e6", sa.BigInteger),
        sa.Column("dq_e3", sa.BigInteger),
        sa.Column("dq_pct_e4", sa.BigInteger),  # % x 1e4; NULL when the base is negligible (C4) or no quantity
        sa.Column("flow_paise", sa.BigInteger),
        sa.Column("price_effect_paise", sa.BigInteger),
        sa.Column("r_i_e6", sa.BigInteger),  # instrument price return, % x 1e6
        sa.Column("r_p_e6", sa.BigInteger),  # scheme NAV return, % x 1e6
        sa.Column("passive_w_e6", sa.BigInteger),
        sa.Column("active_dw_e6", sa.BigInteger),  # percentage points x 1e6
        sa.Column("status", sa.String(12), nullable=False),  # NEW EXIT ADD TRIM HOLD REENTRY NA
        sa.Column("negligible_base", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("months_held", sa.Integer, nullable=False),
        sa.Column("rank_in_scheme", sa.Integer),
        sa.Column("holders", sa.Integer),  # loaded schemes holding it this month
        sa.Column("holders_of", sa.Integer),  # loaded schemes this month
        sa.Column("estimated", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text),
        sa.Column("source_file_id", sa.Integer),
        sa.Column("source_row", sa.Integer),
        sa.Column("prev_source_file_id", sa.Integer),
        sa.Column("prev_source_row", sa.Integer),
    )
    op.create_index("ix_mhc_month", "mart_holding_change", ["month"])


def downgrade() -> None:
    op.drop_table("mart_holding_change")
