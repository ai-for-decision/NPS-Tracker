"""Fact sheet for a video: the exact numbers for the funds it covers, read from the local database.

Every number here comes from mart_holding_change / scheme_month (computed by nps.compute.holding_change),
never from speech. The AI step is told to use only these numbers; the checks step flags any other.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

import sqlalchemy as sa

from nps.api.holdings import category
from nps.db import DB

MOVE_STATUSES = ("NEW", "EXIT", "ADD", "TRIM", "REENTRY")


@dataclass
class Move:
    name: str
    group: str
    status: str
    w_prev: float | None   # % of fund
    w: float | None
    flow_cr: float | None  # ₹ crore bought (+) / sold (-) at month-end price
    dq_pct: float | None   # change in quantity, %


@dataclass
class FundFacts:
    scheme_key: str
    name: str
    month: date
    prev_month: date | None
    aum_cr: float
    aum_prev_cr: float | None
    groups: dict[str, tuple[float | None, float]] = field(default_factory=dict)  # group -> (prev %, now %)
    moves: list[Move] = field(default_factory=list)       # stocks, foreign stocks, ETFs, REITs
    debt_moves: list[Move] = field(default_factory=list)  # bonds, money market
    mentioned: list[Move] = field(default_factory=list)   # other holdings the video names


def _cr(paise) -> float | None:
    return None if paise is None else paise / 1e9


def _pct(e6) -> float | None:
    return None if e6 is None else e6 / 1e6


def scope(db: DB, month: date, category_code: str | None, scheme_keys: list[str] | None) -> tuple[list[dict], list[dict], list[dict]]:
    """Funds in scope (loaded for the month), funds in the category NOT loaded that month, and instruments they held
    this month or last (for name matching)."""
    t = db.t
    with db.engine.connect() as c:
        q = (sa.select(t.scheme.c.scheme_key, t.scheme.c.display_name, t.scheme.c.category, t.pension_fund.c.short_name)
             .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id))
        if scheme_keys:
            q = q.where(t.scheme.c.scheme_key.in_(scheme_keys))
        elif category_code:
            q = q.where(t.scheme.c.category == category_code)
        funds = [dict(r._mapping) for r in c.execute(q)]
        loaded = {r.scheme_key for r in c.execute(sa.select(t.scheme_month.c.scheme_key).where(t.scheme_month.c.month == month))}
        m = t.mart_holding_change
        keys = [f["scheme_key"] for f in funds if f["scheme_key"] in loaded]
        ins = c.execute(
            sa.select(t.instrument.c.instrument_id, t.instrument.c.name).distinct()
            .join(m, m.c.instrument_id == t.instrument.c.instrument_id)
            .where(m.c.scheme_key.in_(keys), m.c.month == month, t.instrument.c.asset_type.in_(
                ("equity", "foreign_equity", "foreign_fund", "mf_unit", "reit_invit", "preference")))).all()  # gold/silver: topics
    present = [f for f in funds if f["scheme_key"] in loaded]
    missing = [f for f in funds if f["scheme_key"] not in loaded]
    return present, missing, [dict(r._mapping) for r in ins]


_MAIN = ("equity", "preference", "foreign_equity", "foreign_fund", "mf_unit", "reit_invit")
_DEBT = ("debt", "govt_security")


def move_row(r) -> Move:
    """One mart_holding_change row (joined with instrument name and asset_type) as rounded card numbers.
    The only place these numbers are converted: the fact sheet and the live annotator both use it."""
    return Move(
        name=" ".join(r.name.split()), group=category(r.asset_type, r.name), status=r.status,
        w_prev=None if r.w_prev_e6 is None else round(_pct(r.w_prev_e6), 2), w=round(_pct(r.w_e6), 2),
        flow_cr=None if r.flow_paise is None else round(_cr(r.flow_paise), 1),
        dq_pct=None if r.dq_pct_e4 is None or r.status in ("NEW", "EXIT") else round(r.dq_pct_e4 / 10_000, 1))


def fund_facts(db: DB, scheme_key: str, display_name: str, month: date, mentioned_ids: set[int] = frozenset(),
               top_main: int = 10, top_debt: int = 4) -> FundFacts:
    """Allocation by asset group (this month vs last), the biggest stock/ETF/REIT moves, the biggest bond moves,
    and the rows for every holding the video mentions (whatever its status)."""
    t = db.t
    m = t.mart_holding_change
    with db.engine.connect() as c:
        sm = c.execute(sa.select(t.scheme_month).where(t.scheme_month.c.scheme_key == scheme_key)
                       .order_by(t.scheme_month.c.month)).all()
        rows = c.execute(
            sa.select(m, t.instrument.c.name, t.instrument.c.asset_type)
            .join(t.instrument, t.instrument.c.instrument_id == m.c.instrument_id)
            .where(m.c.scheme_key == scheme_key, m.c.month == month)).all()
    by_month = {(x.month if isinstance(x.month, date) else date.fromisoformat(str(x.month))): x for x in sm}
    cur = by_month[month]
    prevs = [mo for mo in by_month if mo < month]
    prev = max(prevs) if prevs else None
    ff = FundFacts(scheme_key, display_name, month, prev, _cr(cur.aum_paise), _cr(by_month[prev].aum_paise) if prev else None)

    g_now, g_prev = defaultdict(float), defaultdict(float)
    has_prev = False
    for r in rows:
        grp = category(r.asset_type, r.name)
        g_now[grp] += _pct(r.w_e6) or 0.0
        if r.w_prev_e6 is not None:
            has_prev = True
            g_prev[grp] += _pct(r.w_prev_e6)
    for grp in sorted(set(g_now) | set(g_prev), key=lambda g: -g_now.get(g, 0.0)):
        ff.groups[grp] = (round(g_prev[grp], 2) if has_prev else None, round(g_now[grp], 2))

    def top(types, n):
        xs = [r for r in rows if r.status in MOVE_STATUSES and r.asset_type in types]
        return sorted(xs, key=lambda r: -abs(r.flow_paise or 0))[:n]

    main, debt = top(_MAIN, top_main), top(_DEBT, top_debt)
    ff.moves = [move_row(r) for r in main]
    ff.debt_moves = [move_row(r) for r in debt]
    shown = {r.instrument_id for r in main + debt}
    ff.mentioned = [move_row(r) for r in rows if r.instrument_id in mentioned_ids and r.instrument_id not in shown
                    and r.asset_type != "derivative" and max(_pct(r.w_e6) or 0, _pct(r.w_prev_e6) or 0) >= 0.05]
    return ff


def _f(x, suffix="", dp=2) -> str:
    return "–" if x is None else f"{x:,.{dp}f}{suffix}"


_HEAD = ("| Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |\n"
         "|---|---|---:|---:|---:|---:|")


def _table(moves: list[Move]) -> list[str]:
    return [_HEAD] + [f"| {mv.name} | {mv.status} | {_f(mv.w_prev, '%')} | {_f(mv.w, '%')} | {_f(mv.flow_cr, dp=1)} | "
                      f"{_f(mv.dq_pct, '%', 1)} |" for mv in moves]


def to_markdown(facts: list[FundFacts], missing: list[dict]) -> str:
    out = ["Status: NEW = bought for the first time, EXIT = sold completely, ADD / TRIM = units up / down by 5% or more, "
           "HOLD = units roughly unchanged, REENTRY = bought back after an exit. ₹ bought/sold is valued at the month-end price.\n"]
    for ff in facts:
        prev = ff.prev_month.strftime("%b %Y") if ff.prev_month else "no earlier month loaded"
        out.append(f"## {ff.name} — {ff.month:%B %Y} (compared with {prev})")
        aum = f"₹{ff.aum_cr:,.0f} cr"
        if ff.aum_prev_cr:
            aum += f" (was ₹{ff.aum_prev_cr:,.0f} cr)"
        out.append(f"AUM: {aum}\n")
        out.append("| Asset group | % of fund, previous month | % of fund, this month |\n|---|---:|---:|")
        for g, (p, n) in ff.groups.items():
            if abs(n) >= 0.05 or (p and abs(p) >= 0.05):
                out.append(f"| {g} | {_f(p, '%')} | {_f(n, '%')} |")
        if ff.moves:
            out += ["\nBiggest moves in stocks, foreign stocks, ETFs and REITs:\n", *_table(ff.moves)]
        if ff.debt_moves:
            out += ["\nBiggest moves in bonds and money market:\n", *_table(ff.debt_moves)]
        if ff.mentioned:
            out += ["\nOther holdings named in the video:\n", *_table(ff.mentioned)]
        out.append("")
    if missing:
        out.append("## Funds in this category with no data for this month")
        out.append("No numbers are available for these; do not state any.\n")
        for f in missing:
            out.append(f"- {f['display_name']}")
    return "\n".join(out)
