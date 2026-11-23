"""Holdings: instrument master + aliases, portfolio files, scheme months, holdings, corporate actions.

Money is integer paise; quantity is integer thousandths (MF units have 3 decimals);
weights are integer percent x 1e6 (7.130530% -> 7130530). No floats are stored.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def _ts(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "instrument",
        sa.Column("instrument_id", sa.Integer, primary_key=True),
        sa.Column("asset_type", sa.String(20), nullable=False),  # equity, reit_invit, mf_unit, treps_repo, cash_nca, ...
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("isin", sa.String(12), unique=True),
        sa.Column("industry", sa.String(200)),
        _ts("created_at"),
    )
    op.create_table(
        "instrument_alias",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source", sa.String(40), nullable=False),  # pf key
        sa.Column("raw_name", sa.String(300), nullable=False),
        sa.Column("raw_isin", sa.String(40), nullable=False, server_default=""),
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.instrument_id")),  # NULL = unmapped, in review queue
        sa.Column("confidence", sa.String(20), nullable=False),  # isin | rule | manual | unmapped
        sa.Column("reviewed_by", sa.String(40)),
        _ts("created_at"),
        sa.UniqueConstraint("source", "raw_name", "raw_isin"),
    )
    op.create_table(
        "portfolio_file",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), nullable=False),
        sa.Column("pf", sa.String(40), nullable=False),
        sa.Column("scheme_key", sa.String(80), sa.ForeignKey("scheme.scheme_key")),
        sa.Column("sheet", sa.String(60)),
        sa.Column("month", sa.Date),  # first day of the portfolio month
        sa.Column("as_of", sa.Date),
        sa.Column("parser", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),  # loaded | quarantined | superseded
        sa.Column("aum_paise", sa.BigInteger),
        sa.Column("rows", sa.Integer),
        sa.Column("sum_weight_e6", sa.BigInteger),
        sa.Column("sum_value_paise", sa.BigInteger),
        sa.Column("mapped_value_e6", sa.BigInteger),  # % of value mapped to an instrument, x 1e6
        sa.Column("checks_json", sa.Text),
        sa.Column("reason", sa.Text),
        _ts("loaded_at"),
        sa.UniqueConstraint("raw_file_id", "sheet"),
    )
    op.create_table(
        "scheme_month",
        sa.Column("scheme_key", sa.String(80), sa.ForeignKey("scheme.scheme_key"), primary_key=True),
        sa.Column("month", sa.Date, primary_key=True),
        sa.Column("as_of", sa.Date, nullable=False),
        sa.Column("aum_paise", sa.BigInteger, nullable=False),
        sa.Column("portfolio_file_id", sa.Integer, sa.ForeignKey("portfolio_file.id"), nullable=False),
    )
    op.create_table(
        "holding",
        sa.Column("scheme_key", sa.String(80), primary_key=True),
        sa.Column("month", sa.Date, primary_key=True),
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.instrument_id"), primary_key=True),
        sa.Column("leg", sa.String(10), primary_key=True, server_default="long"),
        sa.Column("quantity_e3", sa.BigInteger),  # NULL when the file gives no quantity (e.g. TREPS, NCA)
        sa.Column("market_value_paise", sa.BigInteger, nullable=False),
        sa.Column("pct_aum_e6", sa.BigInteger),  # as disclosed; NULL if not given
        sa.Column("source_file_id", sa.Integer, sa.ForeignKey("portfolio_file.id"), nullable=False),
        sa.Column("source_row", sa.Integer, nullable=False),  # 1-based spreadsheet row
        sa.Column("raw_name", sa.String(300), nullable=False),
        sa.Column("section", sa.String(120)),
    )
    op.create_index("ix_holding_instrument", "holding", ["instrument_id", "month"])
    op.create_table(
        "corporate_action",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),  # split, bonus, demerger, merger, isin_change
        sa.Column("effective_date", sa.Date, nullable=False),
        sa.Column("from_instrument_id", sa.Integer, sa.ForeignKey("instrument.instrument_id"), nullable=False),
        sa.Column("to_instrument_id", sa.Integer, sa.ForeignKey("instrument.instrument_id")),
        sa.Column("ratio_num", sa.Integer, nullable=False),  # new shares per ratio_den old shares
        sa.Column("ratio_den", sa.Integer, nullable=False),
        sa.Column("source_url", sa.Text, nullable=False),  # every action must cite where it came from
        sa.Column("note", sa.Text),
        _ts("created_at"),
    )


def downgrade() -> None:
    for t in ["corporate_action", "holding", "scheme_month", "portfolio_file", "instrument_alias", "instrument"]:
        op.drop_table(t)
