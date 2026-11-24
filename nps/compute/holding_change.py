"""Month-on-month holding changes (correctness rules C1-C5). One definition per number.

For instrument i in scheme s, month t, previous calendar month t-1 (only if loaded):
- Value V   = disclosed market value (C1). Weight w = V / AUM (AUM = the file's GRAND TOTAL).
- Price P   = V / q, the month-end price implied by the file. Not available for lines without a
              quantity (TREPS, cash, net current assets, aggregated MF), which get status NA.
- q_{t-1} is first adjusted for corporate actions effective after t-1's statement date and on or
  before t's (split/bonus: x num/den; merger/isin_change: moves to the new instrument).
- Flow ₹      = (q_t - q_{t-1}) x P_t                (C2)
- Price effect = q_{t-1} x (P_t - P_{t-1})           (C2)   flow + price effect = V_t - V_{t-1} exactly
- r_i = P_t / P_{t-1} - 1;  r_p = scheme NAV return between the two statement dates
- Passive weight = w_{t-1} x (1 + r_i) / (1 + r_p);  active Δw = w_t - passive weight   (C3)
- Minimum base (C4): w_{t-1} < 0.05% or q_{t-1} < 1% of q_t -> negligible_base, no Δq % shown.
- Status (C5): NEW (not held last month nor ever before in loaded history), REENTRY (held in an
  earlier loaded month, not last month), EXIT (held last month, not now), ADD / TRIM (|Δq| >= 5%
  of q_{t-1}), HOLD (|Δq| < 5%), NA (no quantity, or previous month not loaded).
- EXIT needs P_t for a stock no longer in the file: use the price implied by another loaded scheme
  holding it on the same statement date (price_source other_pf:<pf>); else P_{t-1}, marked estimated.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

import sqlalchemy as sa

from nps.db import DB

NEGLIGIBLE_W = Decimal("0.0005")  # 0.05% of AUM
NEGLIGIBLE_Q = Decimal("0.01")  # 1% of current shares
CHANGE_Q = Decimal("0.05")  # 5% for ADD / TRIM


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x))


def prev_month(m: date) -> date:
    return date(m.year - 1, 12, 1) if m.month == 1 else date(m.year, m.month - 1, 1)


def _int(x: Decimal | None, scale: int) -> int | None:
    return None if x is None else int((x * scale).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass
class Pos:
    q: Decimal | None  # shares/units
    v: Decimal  # rupees
    file_id: int
    row: int


@dataclass
class Month:
    month: date
    as_of: date
    aum: Decimal
    pos: dict[tuple[int, str], Pos]  # (instrument_id, leg) -> Pos


def change_row(key, cur: Month, prev: Month | None, held_before: bool, r_p: Decimal | None,
               other_price: Decimal | None, q_prev_adj: Decimal | None) -> dict:
    """All C1-C5 numbers for one instrument. Pure function (tested directly)."""
    c, p = cur.pos.get(key), prev.pos.get(key) if prev else None
    v = c.v if c else Decimal(0)
    w = v / cur.aum
    out = dict(instrument_id=key[0], leg=key[1], v_paise=_int(v, 100), w_e6=_int(w * 100, 1_000_000),
               q_e3=_int(c.q, 1000) if c and c.q is not None else (0 if p and p.q is not None else None),
               source_file_id=c.file_id if c else None, source_row=c.row if c else None,
               prev_source_file_id=p.file_id if p else None, prev_source_row=p.row if p else None,
               estimated=False, negligible_base=False, notes=None, dq_pct_e4=None, flow_paise=None,
               price_effect_paise=None, passive_w_e6=None, active_dw_e6=None)
    if prev is None:
        # No previous month to compare with: we cannot know whether it is new, so never guess (rule 2).
        out.update(status="NA", notes="previous month not loaded")
        if c and c.q:
            out["price_e4"] = _int(c.v / c.q, 10_000)
            out["price_source"] = "file"
        return out
    vp = p.v if p else Decimal(0)
    wp = vp / prev.aum
    out.update(v_prev_paise=_int(vp, 100), w_prev_e6=_int(wp * 100, 1_000_000))
    qty_line = (c and c.q is not None) or (p and p.q is not None)
    if not qty_line:
        out["status"] = "NA"
        return out
    if (c is not None and c.q is None) or (p is not None and p.q is None):
        # a share count in one month but not the other (e.g. a line disclosed without quantity): no change can be measured
        out.update(status="NA", notes="quantity not disclosed in one of the two months")
        return out
    q = c.q if c else Decimal(0)
    qp = q_prev_adj if q_prev_adj is not None else (p.q if p else Decimal(0))
    out["q_prev_e3"] = _int(qp, 1000)
    with localcontext() as ctx:
        ctx.prec = 34
        P = (c.v / c.q) if c and c.q else None
        source = "file" if P is not None else None
        Pp = (vp / qp) if p and qp else None
        if P is None and qp:  # EXIT: no price in our own file
            if other_price is not None:
                P, source = other_price, "other_pf"
            else:
                P, source, out["estimated"] = Pp, "estimated_prev", True
                out["notes"] = "exit valued at last month's price (no month-end price available)"
        out.update(price_e4=_int(P, 10_000), price_prev_e4=_int(Pp, 10_000), price_source=source)
        dq = q - qp
        out["dq_e3"] = _int(dq, 1000)
        if P is not None:
            out["flow_paise"] = _int(dq * P, 100)
            out["price_effect_paise"] = _int(qp * (P - Pp), 100) if Pp is not None else 0
        r_i = (P / Pp - 1) if (P is not None and Pp) else None
        out["r_i_e6"] = _int(r_i * 100, 1_000_000) if r_i is not None else None
        out["r_p_e6"] = _int(r_p * 100, 1_000_000) if r_p is not None else None
        if r_p is not None:
            passive = wp * (1 + (r_i or 0)) / (1 + r_p) if qp else Decimal(0)
            out["passive_w_e6"] = _int(passive * 100, 1_000_000)
            out["active_dw_e6"] = _int((w - passive) * 100, 1_000_000)
        negligible = bool(qp) and q > 0 and (wp < NEGLIGIBLE_W or qp < NEGLIGIBLE_Q * q)
        out["negligible_base"] = negligible
        if qp and not negligible:
            out["dq_pct_e4"] = _int(dq / qp * 100, 10_000)
    if not qp and q > 0:
        out["status"] = "REENTRY" if held_before else "NEW"
    elif qp and q == 0:
        out["status"] = "EXIT"
    elif abs(dq) >= CHANGE_Q * qp:
        out["status"] = "ADD" if dq > 0 else "TRIM"
    else:
        out["status"] = "HOLD"
    return out


def _nav_return(conn, t, scheme_key: str, d0: date, d1: date) -> tuple[Decimal | None, str | None]:
    """Scheme NAV return between two statement dates: POP variant, else DIRECT, else GS, else any."""
    rows = conn.execute(sa.select(t.variant.c.code, t.variant.c.plan).where(t.variant.c.scheme_key == scheme_key)).all()
    order = {"POP": 0, "DIRECT": 1, "GS": 2}
    for code, plan in sorted(rows, key=lambda r: order.get(r.plan, 9)):
        navs = dict(conn.execute(sa.select(t.nav_daily.c.nav_date, t.nav_daily.c.nav_e6).where(
            t.nav_daily.c.code == code, t.nav_daily.c.nav_date.in_([d0, d1]))).all())
        navs = {_d(k): v for k, v in navs.items()}
        if d0 not in navs:  # before a new class launched, its history is the predecessor's (as NPS Trust publishes)
            link = conn.execute(sa.select(t.variant_link).where(t.variant_link.c.code == code)).first()
            if link and d0 < _d(link.link_date):
                v0 = conn.execute(sa.select(t.nav_daily.c.nav_e6).where(
                    t.nav_daily.c.code == link.predecessor_code, t.nav_daily.c.nav_date == d0)).scalar()
                if v0 is not None:
                    navs[d0] = v0
        if d0 in navs and d1 in navs:
            return Decimal(navs[d1]) / Decimal(navs[d0]) - 1, code
    return None, None


def recompute(db: DB) -> int:
    t = db.t
    with db.engine.connect() as conn:
        sms = conn.execute(sa.select(t.scheme_month)).all()
        hold = conn.execute(sa.select(t.holding)).all()
        actions = conn.execute(sa.select(t.corporate_action)).all()
        months: dict[str, dict[date, Month]] = defaultdict(dict)
        for sm in sms:
            months[sm.scheme_key][_d(sm.month)] = Month(_d(sm.month), _d(sm.as_of), Decimal(sm.aum_paise) / 100, {})
        for h in hold:
            m = months[h.scheme_key][_d(h.month)]
            m.pos[(h.instrument_id, h.leg)] = Pos(
                None if h.quantity_e3 is None else Decimal(h.quantity_e3) / 1000,
                Decimal(h.market_value_paise) / 100, h.source_file_id, h.source_row)
        # same-date prices across schemes, for exits: (instrument, as_of) -> (price, scheme)
        price_on: dict[tuple[int, date], tuple[Decimal, str]] = {}
        for sk, ms in months.items():
            for m in ms.values():
                for (iid, _leg), p in m.pos.items():
                    if p.q:
                        price_on.setdefault((iid, m.as_of), (p.v / p.q, sk))
        nav_r = {}
        for sk, ms in months.items():
            for m in ms.values():
                pm = ms.get(prev_month(m.month))
                if pm:
                    nav_r[(sk, m.month)] = _nav_return(conn, t, sk, pm.as_of, m.as_of)
    out = []
    holders = defaultdict(set)
    loaded_by_month = defaultdict(set)
    for sk, ms in months.items():
        for m in ms.values():
            loaded_by_month[m.month].add(sk)
            for (iid, _leg), p in m.pos.items():
                if p.v:
                    holders[(iid, m.month)].add(sk)
    for sk, ms in months.items():
        seen: set = set()
        for mo in sorted(ms):
            cur, prev = ms[mo], ms.get(prev_month(mo))
            keys = set(cur.pos) | (set(prev.pos) if prev else set())
            q_adj: dict = {}
            if prev:
                for a in actions:
                    eff = _d(a.effective_date)
                    if not (prev.as_of < eff <= cur.as_of):
                        continue
                    src = prev.pos.get((a.from_instrument_id, "long"))
                    if not src or src.q is None:
                        continue
                    ratio = Decimal(a.ratio_num) / Decimal(a.ratio_den)
                    if a.kind in ("split", "bonus"):
                        q_adj[(a.from_instrument_id, "long")] = src.q * ratio
                    elif a.kind in ("merger", "isin_change") and a.to_instrument_id:
                        q_adj[(a.to_instrument_id, "long")] = q_adj.get((a.to_instrument_id, "long"), Decimal(0)) + src.q * ratio
                        q_adj[(a.from_instrument_id, "long")] = Decimal(0)
                        keys.add((a.to_instrument_id, "long"))
            r_p, nav_code = nav_r.get((sk, mo), (None, None))
            rows = []
            for key in keys:
                op = price_on.get((key[0], cur.as_of))
                other = op[0] if op and op[1] != sk else None
                r = change_row(key, cur, prev, key in seen and not (prev and key in prev.pos), r_p, other, q_adj.get(key))
                if r.get("price_source") == "other_pf" and op:
                    r["price_source"] = f"other_pf:{op[1].split(':')[0]}"
                if r_p is None and prev and r["status"] != "NA":
                    r["notes"] = (r["notes"] + "; " if r["notes"] else "") + "no NAV on both statement dates; active weight not computed"
                r.update(scheme_key=sk, month=mo, prev_month=prev.month if prev else None,
                         holders=len(holders[(key[0], mo)]), holders_of=len(loaded_by_month[mo]))
                rows.append(r)
            # months held (consecutive loaded months with a position, ending now) and rank by value
            for r in rows:
                n, m2 = 0, mo
                while m2 in ms and ms[m2].pos.get((r["instrument_id"], r["leg"])) and ms[m2].pos[(r["instrument_id"], r["leg"])].v:
                    n += 1
                    m2 = prev_month(m2)
                r["months_held"] = n
            ranked = sorted((r for r in rows if r["v_paise"] and r["v_paise"] > 0), key=lambda r: -r["v_paise"])
            for i, r in enumerate(ranked, 1):
                r["rank_in_scheme"] = i
            seen |= set(cur.pos)
            out += rows
    cols = [c.name for c in t.mart_holding_change.columns]
    with db.engine.begin() as conn:
        conn.execute(t.mart_holding_change.delete())
        for i in range(0, len(out), 2000):
            conn.execute(t.mart_holding_change.insert(), [{c: r.get(c) for c in cols} for r in out[i:i + 2000]])
    return len(out)
