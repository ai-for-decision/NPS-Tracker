"""Raw file store, pension fund / scheme / variant master, daily NAV, returns mart.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _ts(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.current_timestamp(), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "raw_file",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("path", sa.String(500), nullable=False),
        sa.Column("bytes", sa.Integer, nullable=False),
        sa.Column("content_type", sa.String(120)),
        sa.Column("first_url", sa.Text, nullable=False),
        _ts("first_fetched_at"),
    )
    op.create_table(
        "fetch_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source", sa.String(40), nullable=False, index=True),
        sa.Column("url", sa.Text, nullable=False),
        _ts("fetched_at"),
        sa.Column("http_status", sa.Integer),
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id")),
        sa.Column("etag", sa.String(200)),
        sa.Column("last_modified", sa.String(100)),
        sa.Column("error", sa.Text),
    )
    op.create_table(
        "pension_fund",
        sa.Column("pfm_id", sa.String(10), primary_key=True),  # PFM001
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("short_name", sa.String(40)),
    )
    op.create_table(
        "scheme",  # a portfolio
        sa.Column("scheme_key", sa.String(80), primary_key=True),  # PFM001:SCHEME E - TIER I
        sa.Column("pfm_id", sa.String(10), sa.ForeignKey("pension_fund.pfm_id"), nullable=False, index=True),
        sa.Column("family", sa.String(80), nullable=False),  # SCHEME E - TIER I
        sa.Column("asset_class", sa.String(10)),  # E C G A or NULL
        sa.Column("tier", sa.String(5)),  # I II or NULL
    )
    op.create_table(
        "variant",  # a NAV series
        sa.Column("code", sa.String(10), primary_key=True),  # SM001003
        sa.Column("scheme_key", sa.String(80), sa.ForeignKey("scheme.scheme_key"), nullable=False, index=True),
        sa.Column("plan", sa.String(10), nullable=False),  # POP GS DIRECT NA
        sa.Column("short_label", sa.String(120)),  # SCHEME E - TIER I POP (NPS Trust label)
        sa.Column("published_name", sa.String(200), nullable=False),
        sa.Column("sector", sa.String(30)),  # government-sector / non-government-sector
        sa.Column("classified", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "variant_link",  # history before link_date comes from predecessor (as NPS Trust publishes it)
        sa.Column("code", sa.String(10), sa.ForeignKey("variant.code"), primary_key=True),
        sa.Column("predecessor_code", sa.String(10), nullable=False),
        sa.Column("link_date", sa.Date, nullable=False),
        sa.Column("evidence_raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id")),
    )
    op.create_table(
        "nav_daily",
        sa.Column("code", sa.String(10), primary_key=True),
        sa.Column("nav_date", sa.Date, primary_key=True),
        sa.Column("nav_e6", sa.BigInteger, nullable=False),  # NAV x 1e6, exact
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), nullable=False),
    )
    op.create_table(
        "nav_conflict",  # same code+date published with a different value; never overwritten silently
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column("nav_date", sa.Date, nullable=False),
        sa.Column("stored_e6", sa.BigInteger, nullable=False),
        sa.Column("new_e6", sa.BigInteger, nullable=False),
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id"), nullable=False),
        _ts("seen_at"),
        sa.UniqueConstraint("code", "nav_date", "new_e6", "raw_file_id"),
    )
    op.create_table(
        "quarantine",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("raw_file_id", sa.Integer, sa.ForeignKey("raw_file.id")),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        _ts("created_at"),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "mart_variant_return",
        sa.Column("as_of", sa.Date, primary_key=True),
        sa.Column("code", sa.String(10), primary_key=True),
        sa.Column("period", sa.String(4), primary_key=True),  # 1D 1W 1M 3M 6M YTD 1Y 3Y 5Y 7Y 10Y SI
        sa.Column("start_date", sa.Date),
        sa.Column("start_nav_e6", sa.BigInteger),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("end_nav_e6", sa.BigInteger, nullable=False),
        sa.Column("ret_e4", sa.BigInteger),  # return in % x 1e4; NULL = not available
        sa.Column("method", sa.String(6)),  # abs | cagr
        sa.Column("uses_link", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("category", sa.String(120)),
        sa.Column("rank", sa.Integer),
        sa.Column("rank_of", sa.Integer),
        sa.Column("note", sa.String(200)),
    )


def downgrade() -> None:
    for t in ["mart_variant_return", "quarantine", "nav_conflict", "nav_daily", "variant_link",
              "variant", "scheme", "pension_fund", "fetch_log", "raw_file"]:
        op.drop_table(t)
