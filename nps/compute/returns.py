"""Trailing returns and category ranks per NAV variant. One definition, used everywhere.

Definitions (M1):
- Series: the variant's own NAVs, plus its predecessor's NAVs before the link date, exactly as
  NPS Trust publishes the joined history (variant_link). Returns that reach into the
  predecessor part carry uses_link = True.
- End: the variant's latest NAV on or before the as-of date.
- Start for a period: the calendar date end − period (1D = the previous NAV date; 1W = 7 days;
  months/years by calendar, day clipped to month end; YTD = 31 Dec of the previous year;
  SI = NPS Trust's published inception date, or the first NAV if NPS Trust publishes none).
  If that date has no NAV, use the latest NAV before it, at most 10 days earlier.
  If the series doesn't reach that far back, the return is not available (never estimated).
- Return: absolute % for periods up to 1 year; CAGR for longer periods using actual days,
  (end/start)^(365/days) − 1, where days = end date − start date. This is NPS Trust's convention
  (checked 24 Nov 2026: SBI E Tier I GS 3Y = 9.69% as on 20 Nov 2026; 1/years would give 9.70%).
  SI: absolute if under 365 days, else the same days-based CAGR.
- Rank: within category (NPS Trust's label, e.g. 'SCHEME E - TIER I POP'), highest return = 1,
  ties share a rank; only variants whose end date equals the as-of date are ranked.
- Stored as integer % × 1,000,000. Shown rounded half-up to 2 decimals by display_pct(), the only
  rounding step (rounding a 4-dp value again caused 7.25496% to show as 7.26).
"""

from __future__ import annotations

import bisect
import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext

import sqlalchemy as sa

from nps.db import DB
from nps.normalise.variants import category as category_of

PERIODS = ["1D", "1W", "1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y", "7Y", "10Y", "SI"]
MAX_LOOKBACK_DAYS = 10


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def target_date(end: date, period: str) -> date | None:
    if period == "1W":
        return end - timedelta(days=7)
    if period.endswith("M"):
        return add_months(end, -int(period[:-1]))
    if period == "YTD":
        return date(end.year - 1, 12, 31)
    if period.endswith("Y"):
        return add_months(end, -12 * int(period[:-1]))
    return None  # 1D and SI are handled from the series itself


@dataclass
class Series:
    dates: list[date]
    navs: list[int]  # nav_e6
    link_date: date | None
    inception: date | None = None

    def at_or_before(self, d: date, max_back: int = MAX_LOOKBACK_DAYS) -> tuple[date, int] | None:
        i = bisect.bisect_right(self.dates, d) - 1
        if i < 0 or (d - self.dates[i]).days > max_back:
            return None
        return self.dates[i], self.navs[i]


def compute_return(start_e6: int, end_e6: int, period: str, start: date, end: date) -> tuple[int, str]:
    with localcontext() as ctx:
        ctx.prec = 34
        ratio = Decimal(end_e6) / Decimal(start_e6)
        days = (end - start).days
        annualise = (period == "SI" and days >= 365) or (period.endswith("Y") and period != "1Y" and period[:-1].isdigit())
        if annualise:
            pct, method = (ratio ** (Decimal(365) / Decimal(days)) - 1) * 100, "cagr"
        else:
            pct, method = (ratio - 1) * 100, "abs"
        return int((pct * 1_000_000).quantize(Decimal(1), rounding=ROUND_HALF_UP)), method


def display_pct(ret_e6: int | None) -> str | None:
    """The one display rounding for returns: half-up to 2 decimals, e.g. 7254964 -> '7.25'."""
    if ret_e6 is None:
        return None
    return str((Decimal(ret_e6) / Decimal(1_000_000)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def period_row(s: Series, period: str, end: date, end_e6: int) -> dict:
    row = dict(period=period, end_date=end, end_nav_e6=end_e6, start_date=None, start_nav_e6=None,
               ret_e6=None, method=None, uses_link=False, note=None)
    i_end = bisect.bisect_right(s.dates, end) - 1
    if period == "1D":
        start = (s.dates[i_end - 1], s.navs[i_end - 1]) if i_end >= 1 else None
        if start and (end - start[0]).days > MAX_LOOKBACK_DAYS:
            start = None
    elif period == "SI":
        if s.inception and s.inception >= s.dates[0]:
            start = s.at_or_before(s.inception)
        else:
            start = (s.dates[0], s.navs[0])
            row["note"] = "from first NAV (no published inception date)"
        if start is None:
            row["note"] = "no NAV near the inception date"
            return row
    else:
        tgt = target_date(end, period)
        start = None if tgt < s.dates[0] else s.at_or_before(tgt)
    if start is None:
        row["note"] = "not enough history"
        return row
    row["start_date"], row["start_nav_e6"] = start
    row["ret_e6"], row["method"] = compute_return(start[1], end_e6, period, start[0], end)
    row["uses_link"] = bool(s.link_date and start[0] < s.link_date)
    return row


def load_series(db: DB) -> tuple[dict[str, Series], dict[str, str]]:
    t = db.t
    raw: dict[str, list[tuple[date, int]]] = defaultdict(list)
    with db.engine.connect() as conn:
        for code, d, v in conn.execute(sa.select(t.nav_daily.c.code, t.nav_daily.c.nav_date, t.nav_daily.c.nav_e6)
                                       .where(~t.nav_daily.c.code.like("MF%"))):  # NPS only; MF NAVs serve holdings maths
            raw[code].append((d if isinstance(d, date) else date.fromisoformat(str(d)), v))
        links = {r.code: (r.predecessor_code, r.link_date) for r in conn.execute(sa.select(t.variant_link))}
        inceptions = {r.code: (r.inception_date if isinstance(r.inception_date, date) else date.fromisoformat(str(r.inception_date)))
                      for r in conn.execute(sa.select(t.variant_inception))}
        cats = {r.code: category_of(r.short_label, r.published_name)
                for r in conn.execute(sa.select(t.variant.c.code, t.variant.c.short_label, t.variant.c.published_name))}
    series: dict[str, Series] = {}
    for code, pts in raw.items():
        pts = sorted(pts)
        link_date = None
        if code in links:
            pred, ld = links[code]
            ld = ld if isinstance(ld, date) else date.fromisoformat(str(ld))
            pred_pts = sorted(p for p in raw.get(pred, []) if p[0] < ld)
            own = [p for p in pts if p[0] >= ld]
            if pred_pts:
                pts, link_date = pred_pts + own, ld
        series[code] = Series([p[0] for p in pts], [p[1] for p in pts], link_date, inceptions.get(code))
    return series, cats


def compute_as_of(series: dict[str, Series], cats: dict[str, str], as_of: date) -> list[dict]:
    rows = []
    for code, s in series.items():
        hit = s.at_or_before(as_of, max_back=10_000)
        if hit is None:
            continue
        end, end_e6 = hit
        for p in PERIODS:
            r = period_row(s, p, end, end_e6)
            r.update(as_of=as_of, code=code, category=cats.get(code))
            if end != as_of and r["note"] is None:
                r["note"] = f"latest NAV is {end.isoformat()}"
            rows.append(r)
    # ranks
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        if r["ret_e6"] is not None and r["end_date"] == as_of and r["category"]:
            groups[(r["category"], r["period"])].append(r)
    for members in groups.values():
        members.sort(key=lambda r: -r["ret_e6"])
        prev, rank = None, 0
        for i, r in enumerate(members, 1):
            if r["ret_e6"] != prev:
                rank, prev = i, r["ret_e6"]
            r["rank"], r["rank_of"] = rank, len(members)
    return rows


def latest_nav_date(db: DB) -> date | None:
    with db.engine.connect() as conn:
        d = conn.execute(sa.select(sa.func.max(db.t.nav_daily.c.nav_date)).where(~db.t.nav_daily.c.code.like("MF%"))).scalar()
    return None if d is None else (d if isinstance(d, date) else date.fromisoformat(str(d)))


def recompute(db: DB) -> int:
    """Rebuild mart_variant_return for the latest NAV date and for one month earlier (rank change)."""
    as_of = latest_nav_date(db)
    if as_of is None:
        return 0
    series, cats = load_series(db)
    all_dates = sorted({d for s in series.values() for d in s.dates})
    i = bisect.bisect_right(all_dates, add_months(as_of, -1)) - 1
    as_ofs = [as_of] + ([all_dates[i]] if i >= 0 else [])
    t = db.t.mart_variant_return
    total = 0
    with db.engine.begin() as conn:
        conn.execute(t.delete())
        for a in as_ofs:
            rows = compute_as_of(series, cats, a)
            for r in rows:
                r.setdefault("rank", None)
                r.setdefault("rank_of", None)
            for j in range(0, len(rows), 5000):
                conn.execute(t.insert(), rows[j:j + 5000])
            total += len(rows)
    return total
