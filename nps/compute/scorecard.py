"""Monthly fund scorecard for the video reviews. One definition per score; settings in content/scorecard.yaml.

Report card for month M, inside one category (peers = the mutual funds of that category):

RESULTS (from daily NAVs, so every fund in the category has them)
- returns      NAV return over month M. Score = % of peers beaten.
- defence      on days the category fell more than flat_day_pct in the 3 months to the end of M:
               capture = sum of the fund's daily returns / sum of the category's. Lower is better. Score = % of peers beaten.
- sideways     on days the category moved less than flat_day_pct: average daily return above the category's. % of peers beaten.

DECISIONS (from month-end portfolios)
- stock_calls  stock trades made in month M-1, judged by what prices did in month M. A trade is a change in weight that
               prices do not explain (C3 active weight) of at least call_min_pct. Yardstick = the average holding: the return
               in M of everything priced the category held, each fund counting equally (weights are % of fund). A buy is right if the stock beat it, a sell is right
               if the stock lagged it; within the deadband it is "too close" and not counted.
               Score = share of the traded money that was right, 0-100 (50 = coin toss).
- chart        trades made in month M, judged by the month-end price chart at that time (no hindsight). Good = 1, neutral = 0.5,
               bad = 0, weighted by size, x 100. See chart_tag().
- asset_calls  how the fund was split between equity, foreign, gold & silver, REITs, bonds and cash at the end of M-1 vs the
               category average, times how each did in M: sum of (w - avg w) x (return - category return). % of peers beaten.
               Derivatives count as equity (or gold / bonds by name), so hedges lower equity and raise cash.
- sector       same sum over sectors, inside the Indian-equity part only. % of peers beaten.

Why M-1's trades: files say a trade happened some time in the month, not which day. Judged inside the same month, a stock that
rose could have been bought before the rise (good) or after it (chasing): unknowable. One month later the verdict is clear.

Prices are month-end prices implied by the fund files (value / quantity), the median over every fund that holds the stock.
Missing data is never filled: a score that cannot be worked out is None with a reason and the others are re-weighted.
"""

from __future__ import annotations

import calendar
import re
import statistics as st
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

import sqlalchemy as sa
import yaml

from nps import config
from nps.compute.holding_change import prev_month
from nps.compute.sectors import UNKNOWN, SectorBook
from nps.db import DB

CONFIG = config.ROOT / "content" / "scorecard.yaml"
PILLARS = ["returns", "stock_calls", "chart", "asset_calls", "sector", "defence", "sideways"]
LABELS = {"returns": "Returns", "stock_calls": "Right calls", "chart": "Chart timing", "asset_calls": "Asset calls",
          "sector": "Sector picks", "defence": "Defence", "sideways": "Sideways"}
STOCK = {"equity", "preference", "foreign_equity"}
_METAL_LINE = re.compile(r"^\s*(gold|silver)\s*$", re.I)  # a fund's own "Gold" / "Silver" line, whatever it was filed under
_VAGUE_UNIT = re.compile(r"mutual ?fund\s*$", re.I)  # "DSP Mutual Fund": which of its funds is not said
INDIAN = {"equity", "preference", "reit_invit"}
SLEEVES = ["Indian equity", "Foreign", "Gold & silver", "REITs & InvITs", "Bonds", "Cash"]
_GOLD = re.compile(r"\b(gold|silver|goldm|silverm)\b", re.I)
_BOND = re.compile(r"gilt|g-?sec|floating|short[ -](term|duration)|bond|money market|interest rate|\birs\b|\bois\b", re.I)
_LIQUID = re.compile(r"liquid|overnight|money[- ]market|treasury|not itemised", re.I)


def load_config() -> dict:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert set(cfg["weights"]) == set(PILLARS), "content/scorecard.yaml: weights must list exactly " + ", ".join(PILLARS)
    return cfg


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x))


def month_end(m: date) -> date:
    return m.replace(day=calendar.monthrange(m.year, m.month)[1])


def back(m: date, n: int) -> date:
    for _ in range(n):
        m = prev_month(m)
    return m


def sleeve(asset_type: str, name: str) -> str | None:
    """Asset class of a line; None = cash-like (cash is what is left when everything else is taken away)."""
    if _METAL_LINE.match(name):
        return "Gold & silver"
    if asset_type in ("equity", "preference"):
        return "Indian equity"
    if asset_type in ("foreign_equity", "foreign_fund"):
        return "Foreign"
    if asset_type == "reit_invit":
        return "REITs & InvITs"
    if asset_type in ("govt_security", "debt"):
        return "Bonds"
    if asset_type == "commodity" or (asset_type in ("mf_unit", "derivative") and _GOLD.search(name)):
        return "Gold & silver"
    if asset_type == "mf_unit":
        return None if _LIQUID.search(name) else "Bonds" if _BOND.search(name) else "Indian equity"
    if asset_type == "derivative":
        return "Bonds" if _BOND.search(name) else "Indian equity"
    return None


def asset_group(ln: "Line") -> str | None:
    """Non-stock holdings are judged as a group, so swapping one silver ETF for another is not a call. None = not judged."""
    s = sleeve(ln.asset_type, ln.name)
    if s == "Gold & silver":
        return "Silver" if re.search("silver", ln.name, re.I) else "Gold"
    if s == "REITs & InvITs":
        return s
    if ln.asset_type == "mf_unit" and s == "Indian equity":
        return None if _VAGUE_UNIT.search(ln.name) else "Equity ETFs"
    return "Foreign funds" if ln.asset_type == "foreign_fund" else None


# ---------------------------------------------------------------- pure scoring rules (tested directly)
def percentile(values: dict[str, float], higher_is_better: bool = True, min_peers: int = 5) -> dict[str, float]:
    """Share of the other funds beaten (a tie counts half), 0-100. Empty when there are too few funds."""
    if len(values) < max(2, min_peers):
        return {}
    out = {}
    for k, v in values.items():
        others = [x for j, x in values.items() if j != k]
        beaten = sum((x < v) if higher_is_better else (x > v) for x in others) + 0.5 * sum(x == v for x in others)
        out[k] = 100 * beaten / len(others)
    return out


def verdict(side: int, excess_pct: float, deadband: float) -> str:
    """side +1 = bought, -1 = sold. excess = the holding's return minus the average holding's, in % points."""
    if abs(excess_pct) < deadband:
        return "close"
    return "right" if side * excess_pct > 0 else "wrong"


def chart_tag(side: int, prices: list[float], rules: dict) -> tuple[str, float] | None:
    """Month-end prices, oldest first, ending with the month of the trade (needs 4). Returns (tag, 0 / 0.5 / 1).

    Buying:  chased (up 25%+ in 3 months) 0 · falling knife (below average, fell 8%+ this month, 15%+ under its high) 0 ·
             with the trend (above its 3-month average) 1 · otherwise "on weakness" 0.5
    Selling: into strength (up 20%+ in 3 months) 1 · sold late (30%+ under its high) 0 · cut a loser (below average) 1 ·
             otherwise "sold a riser" 0.5
    """
    if len(prices) < 4 or min(prices) <= 0:
        return None
    p, p1, p3 = prices[-1], prices[-2], prices[-4]
    m1, m3 = (p / p1 - 1) * 100, (p / p3 - 1) * 100
    from_high = (p / max(prices) - 1) * 100
    above = p >= sum(prices[-4:-1]) / 3
    if side > 0:
        if m3 >= rules["chase_3m_pct"]:
            return "chased", 0.0
        if not above and m1 <= rules["knife_month_pct"] and from_high <= rules["knife_from_high_pct"]:
            return "falling knife", 0.0
        return ("with the trend", 1.0) if above else ("on weakness", 0.5)
    if m3 >= rules["strength_3m_pct"]:
        return "sold into strength", 1.0
    if from_high <= rules["late_from_high_pct"]:
        return "sold late", 0.0
    return ("sold a riser", 0.5) if above else ("cut a loser", 1.0)


def overall(scores: dict[str, float | None], weights: dict[str, float], min_weight: float) -> float | None:
    """Weighted average of the scores there are; None when they cover less than min_weight % of the weights."""
    total = sum(weights.values())
    have = {k: w for k, w in weights.items() if scores.get(k) is not None}
    if not total or sum(have.values()) / total * 100 < min_weight:
        return None
    return sum(scores[k] * w for k, w in have.items()) / sum(have.values())


def day_split(avg: dict[date, float], flat_pct: float) -> dict[str, list[date]]:
    out = {"up": [], "flat": [], "down": []}
    for d, r in avg.items():
        out["flat" if abs(r) * 100 < flat_pct else "up" if r > 0 else "down"].append(d)
    return out


# ---------------------------------------------------------------- data
@dataclass
class Line:
    name: str
    asset_type: str
    isin: str | None
    q: float | None
    v: float  # rupees, signed
    w: float  # % of the fund, signed


@dataclass
class Book:
    """Everything the scorecard reads, loaded once per request."""
    funds: dict[str, dict] = field(default_factory=dict)  # scheme_key -> {name, amc, code, category}
    lines: dict[tuple[str, date], dict[tuple[int, str], Line]] = field(default_factory=dict)  # (scheme, month) -> holdings
    as_of: dict[tuple[str, date], date] = field(default_factory=dict)
    aum: dict[tuple[str, date], float] = field(default_factory=dict)
    navs: dict[str, tuple[list[date], list[float]]] = field(default_factory=dict)
    price: dict[tuple[int, date], float] = field(default_factory=dict)
    no_return: dict[tuple[int, date], str] = field(default_factory=dict)  # (instrument, month) -> why it is not graded
    sectors: SectorBook | None = None

    def nav_on(self, key: str, d: date) -> float | None:
        """NAV on that day, or the last one up to 5 days before (month-ends fall on weekends)."""
        ds, vs = self.navs.get(key, ([], []))
        i = bisect_right(ds, d) - 1
        return vs[i] if i >= 0 and (d - ds[i]).days <= 5 else None

    def nav_return(self, key: str, d0: date, d1: date) -> float | None:
        a, b = self.nav_on(key, d0), self.nav_on(key, d1)
        return b / a - 1 if a and b else None

    def ret(self, iid: int, m: date) -> float | None:
        """Price return of a holding over month m; None when unknown or not gradeable."""
        if (iid, m) in self.no_return:
            return None
        a, b = self.price.get((iid, prev_month(m))), self.price.get((iid, m))
        return b / a - 1 if a and b else None


def load_book(db: DB, months: list[date]) -> Book:
    t, b = db.t, Book()
    with db.engine.connect() as c:
        rows = c.execute(sa.select(t.scheme.c.scheme_key, t.scheme.c.display_name, t.scheme.c.family, t.scheme.c.category,
                                   t.pension_fund.c.short_name, t.variant.c.code)
                         .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id)
                         .join(t.variant, t.variant.c.scheme_key == t.scheme.c.scheme_key)
                         .where(t.scheme.c.category.is_not(None))).all()
        for r in rows:
            b.funds[r.scheme_key] = {"name": r.display_name or r.family, "amc": r.short_name, "code": r.code, "category": r.category}
        by_code = {f["code"]: k for k, f in b.funds.items()}
        navs = defaultdict(list)
        for code, d, v in c.execute(sa.select(t.nav_daily.c.code, t.nav_daily.c.nav_date, t.nav_daily.c.nav_e6)
                                    .where(t.nav_daily.c.nav_date >= min(months) - timedelta(days=40), t.nav_daily.c.code.in_(list(by_code)))
                                    .order_by(t.nav_daily.c.code, t.nav_daily.c.nav_date)):
            navs[by_code[code]].append((_d(d), v / 1e6))
        b.navs = {k: ([d for d, _ in x], [v for _, v in x]) for k, x in navs.items()}
        for sm in c.execute(sa.select(t.scheme_month).where(t.scheme_month.c.month.in_(months))):
            k = (sm.scheme_key, _d(sm.month))
            b.as_of[k], b.aum[k], b.lines[k] = _d(sm.as_of), sm.aum_paise / 100, {}
        h, i = t.holding, t.instrument
        # fund units: one file writes "NIPPON INDIA MUTUALFUND", another "Nippon India Silver ETF" for the same ISIN
        unit_name: dict[int, str] = {}
        for iid, nm, raw in c.execute(sa.select(i.c.instrument_id, i.c.name, h.c.raw_name).join(h, h.c.instrument_id == i.c.instrument_id)
                                      .where(i.c.asset_type == "mf_unit").distinct()):
            best = unit_name.setdefault(iid, nm)
            if _GOLD.search(raw) and not _GOLD.search(best):
                unit_name[iid] = raw
        quotes: dict[tuple[int, date], list[float]] = defaultdict(list)
        for x in c.execute(sa.select(h.c.scheme_key, h.c.month, h.c.instrument_id, h.c.leg, h.c.quantity_e3, h.c.market_value_paise,
                                     i.c.name, i.c.asset_type, i.c.isin).join(i, i.c.instrument_id == h.c.instrument_id)
                           .where(h.c.month.in_(months))):
            k, m = (x.scheme_key, _d(x.month)), _d(x.month)
            q, v = (None if x.quantity_e3 is None else x.quantity_e3 / 1000), x.market_value_paise / 100
            b.lines[k][(x.instrument_id, x.leg)] = Line(unit_name.get(x.instrument_id, x.name), x.asset_type, x.isin, q, v, v / b.aum[k] * 100)
            if q and q > 0 and v > 0 and x.leg == "long" and x.asset_type != "derivative":
                quotes[(x.instrument_id, m)].append(v / q)
        b.sectors = SectorBook(c, t)
    for k, ps in quotes.items():
        md = st.median(ps)
        if max(ps) / min(ps) < 1.1:  # funds disagree on the price (a demerger or a wrong ISIN): use none of them
            b.price[k] = md
    return b


def mark_splits(b: Book, months: list[date], rules: dict) -> None:
    """Fill b.no_return: price moves that look like a split, bonus or demerger instead of a market move."""
    lo, hi = rules["split_jump"]
    kinds = {iid: ln for ls in b.lines.values() for (iid, _), ln in ls.items()}
    ratios: dict[tuple[int, date], dict[str, float]] = defaultdict(dict)
    for (sk, m), ls in b.lines.items():
        prev = b.lines.get((sk, prev_month(m)), {})
        for key, ln in ls.items():
            p = prev.get(key)
            if p and p.q and ln.q and key[1] == "long" and p.q > 0:
                ratios[(key[0], m)][sk.split(":")[0]] = ln.q / p.q
    for (iid, m), p in b.price.items():
        p0 = b.price.get((iid, prev_month(m)))
        if not p0 or kinds[iid].asset_type not in INDIAN:
            continue
        r = p / p0
        if not lo <= r <= hi:
            b.no_return[(iid, m)] = "price jump (split, bonus or demerger?)"
            continue
        ks = list(ratios.get((iid, m), {}).values())
        if len(ks) >= 2 and abs(r - 1) > 0.12:
            k = st.median(ks)
            same = sum(abs(x / k - 1) < 0.005 for x in ks)
            if abs(k - 1) > 0.05 and same >= 2 and same >= 0.6 * len(ks) and abs(k * r - 1) < 0.25:
                b.no_return[(iid, m)] = "every fund's share count changed by the same ratio (split or bonus?)"


# ---------------------------------------------------------------- building blocks
def trades(b: Book, sk: str, m: date, min_pct: float) -> list[dict] | None:
    """Trades of fund sk during month m: weight changes prices do not explain. None when a month or a NAV is missing."""
    pm = prev_month(m)
    if (sk, m) not in b.lines or (sk, pm) not in b.lines:
        return None
    r_p = b.nav_return(sk, b.as_of[(sk, pm)], b.as_of[(sk, m)])
    if r_p is None:
        return None
    cur, prev, out = b.lines[(sk, m)], b.lines[(sk, pm)], []
    for key in set(cur) | set(prev):
        iid, leg = key
        c, p = cur.get(key), prev.get(key)
        ln = c or p
        if leg != "long" or ln.asset_type not in STOCK | {"reit_invit", "mf_unit", "foreign_fund"} or sleeve(ln.asset_type, ln.name) is None:
            continue
        if (c and c.q is None) or (p and p.q is None) or (iid, m) in b.no_return:
            continue
        w, wp, q, qp = (c.w if c else 0.0), (p.w if p else 0.0), (c.q if c else 0.0), (p.q if p else 0.0)
        if qp and q and abs(q / qp - 1) < 0.05:
            continue  # HOLD
        r_i = b.ret(iid, m)
        dw = w - wp * (1 + (r_i or 0)) / (1 + r_p)
        side = 1 if q > qp else -1
        if abs(dw) < min_pct or (dw > 0) != (side > 0):
            continue
        out.append({"instrument_id": iid, "name": ln.name, "isin": ln.isin, "stock": ln.asset_type in STOCK and not _METAL_LINE.match(ln.name),
                    "group": None if ln.asset_type in STOCK and not _METAL_LINE.match(ln.name) else asset_group(ln), "side": side, "size": abs(dw), "w": w, "w_prev": wp,
                    "status": "NEW" if not qp else "EXIT" if not q else "ADD" if side > 0 else "TRIM",
                    "dq_pct": (q / qp - 1) * 100 if qp and q else None})
    return sorted(out, key=lambda x: -x["size"])


def sleeve_weights(b: Book, sk: str, m: date) -> dict[str, float] | None:
    ls = b.lines.get((sk, m))
    if ls is None:
        return None
    out = dict.fromkeys(SLEEVES, 0.0)
    for ln in ls.values():
        s = sleeve(ln.asset_type, ln.name)
        if s:
            out[s] += ln.w
    out["Cash"] = 100 - sum(v for k, v in out.items() if k != "Cash")
    return out


def pooled_return(b: Book, m: date, keys: list[str], want) -> tuple[float | None, int]:
    """Price return in month m of what these funds held at the end of m-1, weighted by % of fund so that every fund
    counts equally whatever its size (want: which lines to include)."""
    num = den = 0.0
    seen = set()
    for sk in keys:
        for (iid, leg), ln in b.lines.get((sk, prev_month(m)), {}).items():
            if leg != "long" or ln.v <= 0 or ln.asset_type == "derivative" or not want(iid, ln):
                continue
            r = b.ret(iid, m)
            if r is None or (ln.asset_type in ("debt", "govt_security") and abs(r) > 0.1):
                continue
            num, den = num + ln.w * r, den + ln.w
            seen.add(iid)
    return (num / den, len(seen)) if den else (None, 0)


def sector_shares(b: Book, sk: str, m: date) -> dict[str, float] | None:
    """Sector split of the Indian-stock part, adding to 100."""
    ls = b.lines.get((sk, m))
    if ls is None:
        return None
    out: dict[str, float] = defaultdict(float)
    for (_, leg), ln in ls.items():
        if leg == "long" and ln.asset_type in ("equity", "preference") and ln.w > 0:
            out[b.sectors.of(ln.isin).sector] += ln.w
    tot = sum(out.values())
    return {k: v / tot * 100 for k, v in out.items()} if tot else None


def mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs)


# ---------------------------------------------------------------- the report card
def report(db: DB, category: str, month: date, cfg: dict | None = None, book: Book | None = None) -> dict:
    cfg = cfg or load_config()
    R, M, P = cfg["rules"], month, prev_month(month)
    W = {**cfg["weights"], **(cfg.get("weights_by_category", {}).get(category, {}))}
    b = book
    if b is None:
        b = load_book(db, [back(M, i) for i in range(8)])
        mark_splits(b, [], R)
    funds = {k: f for k, f in b.funds.items() if f["category"] == category}
    held = [k for k in funds if (k, P) in b.lines]  # portfolio known at the start of the month
    raw: dict[str, dict[str, dict]] = {k: {} for k in funds}  # fund -> pillar -> {score, value, text, why}
    minp = R["min_peers"]

    def put(pillar: str, scores: dict[str, float], text: dict[str, str], why: dict[str, str], value: dict[str, float]):
        for k in funds:
            raw[k][pillar] = {"score": scores.get(k), "text": text.get(k) if k in scores else None,
                              "why": None if k in scores else why.get(k, f"fewer than {minp} funds to compare"),
                              "value": value.get(k)}

    # --- returns
    d0, d1 = month_end(P), month_end(M)
    done = any(ds and ds[-1] >= d1 - timedelta(days=3) for k, (ds, _) in b.navs.items() if k in funds)
    val = {k: r * 100 for k in funds if done and (r := b.nav_return(k, d0, d1)) is not None}
    avg = mean(val.values()) if val else 0
    put("returns", percentile(val, True, minp), {k: f"{v:+.2f}% (category {avg:+.2f}%)" for k, v in val.items()},
        {k: "no NAV for both month-ends" for k in funds if k not in val}, val)

    # --- defence / sideways (attack is shown, not scored)
    start = month_end(back(M, R["days_window_months"]))
    daily: dict[str, dict[date, float]] = {}
    for k in funds:
        ds, vs = b.navs.get(k, ([], []))
        daily[k] = {ds[i]: vs[i] / vs[i - 1] - 1 for i in range(1, len(ds)) if start < ds[i] <= d1 and (ds[i] - ds[i - 1]).days <= 5}
    all_days = sorted({d for x in daily.values() for d in x})
    full = {k for k in funds if all_days and len(daily[k]) >= 0.95 * len(all_days)}
    days = [d for d in all_days if len(full) and all(d in daily[k] for k in full)] if done else []
    cat = {d: mean(daily[k][d] for k in full) for d in days}
    split = day_split(cat, R["flat_day_pct"])
    cap, side, up = {}, {}, {}
    if len(split["down"]) >= R["min_days"]:
        cap = {k: sum(daily[k][d] for d in split["down"]) / sum(cat[d] for d in split["down"]) * 100 for k in full}
    if len(split["flat"]) >= R["min_days"]:
        side = {k: mean(daily[k][d] - cat[d] for d in split["flat"]) * 10000 for k in full}
    if len(split["up"]) >= R["min_days"]:
        up = {k: sum(daily[k][d] for d in split["up"]) / sum(cat[d] for d in split["up"]) * 100 for k in full}
    nd, nf, nu = len(split["down"]), len(split["flat"]), len(split["up"])
    why = {k: "not enough daily NAVs" for k in funds if k not in full}
    put("defence", percentile(cap, False, minp), {k: f"when the category fell 1%, it fell {v / 100:.2f}% ({nd} down days)" for k, v in cap.items()},
        why | {k: f"only {nd} down days" for k in full if not cap}, cap)
    put("sideways", percentile(side, True, minp), {k: f"{v:+.1f} bps a day vs category ({nf} flat days)" for k, v in side.items()},
        why | {k: f"only {nf} flat days" for k in full if not side}, side)

    # --- the yardstick: the average priced holding of the category
    yard, yard_n = pooled_return(b, M, held, lambda i, ln: sleeve(ln.asset_type, ln.name) not in (None, "Bonds"))

    # --- stock calls (trades of M-1, judged by M) and the list of calls for the screen
    calls: dict[str, list[dict]] = {k: [] for k in funds}
    ungraded: list[dict] = []
    sc, sc_txt, sc_why, sc_val = {}, {}, {}, {}
    for k in funds:
        ts = trades(b, k, P, 0.0)
        if ts is None or yard is None:
            sc_why[k] = "portfolio not loaded" if ts is None else "next month's prices not in yet"
            continue
        groups: dict[str, list[dict]] = defaultdict(list)
        for x in ts:
            r = b.ret(x["instrument_id"], M)
            if x["group"] and r is not None:
                groups[x["group"]].append({**x, "r": r})
            if not x["stock"] or x["size"] < R["call_min_pct"]:
                continue
            if r is None:
                ungraded.append({"fund": funds[k]["name"], "name": x["name"],
                                 "why": b.no_return.get((x["instrument_id"], M), "no fund shows a price for it now")})
                continue
            ex = (r - yard) * 100
            calls[k].append({**x, "kind": "stock", "month": P, "ret": r * 100, "yardstick": yard * 100, "excess": ex,
                             "verdict": verdict(x["side"], ex, R["deadband_pct"]), "impact_bps": x["side"] * x["size"] * ex})
        for name, xs in groups.items():
            net = sum(x["side"] * x["size"] for x in xs)
            if abs(net) < R["call_min_pct"]:
                continue  # swapped one for another
            r = sum(x["r"] * x["size"] for x in xs) / sum(x["size"] for x in xs)
            now, before = (sum(ln.w for ln in b.lines[(k, m)].values() if asset_group(ln) == name) for m in (P, prev_month(P)))
            ex, sd = (r - yard) * 100, 1 if net > 0 else -1
            calls[k].append({"kind": "asset", "name": name, "month": P, "side": sd, "size": abs(net), "w": now, "w_prev": before,
                             "status": "ADD" if sd > 0 else "TRIM", "ret": r * 100, "yardstick": yard * 100, "excess": ex,
                             "verdict": verdict(sd, ex, R["deadband_pct"]), "impact_bps": net * ex, "dq_pct": None, "stock": False,
                             "instrument_id": None, "isin": None})
        g = [x for x in calls[k] if x["kind"] == "stock" and x["verdict"] != "close"]
        if len(g) < R["min_calls"]:
            sc_why[k] = f"only {len(g)} gradeable trade{'' if len(g) == 1 else 's'}"
            continue
        right = [x for x in g if x["verdict"] == "right"]
        sc[k] = 100 * sum(x["size"] for x in right) / sum(x["size"] for x in g)
        sc_val[k] = sum(x["impact_bps"] for x in g)
        sc_txt[k] = f"{len(right)} of {len(g)} trades right, {sc_val[k]:+.0f} bps"
    put("stock_calls", sc, sc_txt, sc_why, sc_val)

    # --- chart timing (trades of M)
    ct, ct_txt, ct_why = {}, {}, {}
    chart: dict[str, list[dict]] = {k: [] for k in funds}
    for k in funds:
        ts = trades(b, k, M, R["call_min_pct"])
        if ts is None:
            ct_why[k] = "portfolio not loaded"
            continue
        for x in ts:
            hist = []
            for i in range(6):  # walk back while there is an unbroken, un-split price
                m = back(M, i)
                p = b.price.get((x["instrument_id"], m))
                if p is None:
                    break
                hist.append(p)
                if (x["instrument_id"], m) in b.no_return:
                    break
            tag = chart_tag(x["side"], hist[::-1], R)
            if tag:
                chart[k].append({**x, "tag": tag[0], "points": tag[1], "month": M})
        if len(chart[k]) < R["min_calls"]:
            ct_why[k] = f"only {len(chart[k])} trade{'' if len(chart[k]) == 1 else 's'} with enough price history"
            continue
        ct[k] = 100 * sum(x["points"] * x["size"] for x in chart[k]) / sum(x["size"] for x in chart[k])
        bad = sum(x["points"] == 0 for x in chart[k])
        ct_txt[k] = f"{len(chart[k])} trades, {bad} against the chart"
    put("chart", ct, ct_txt, ct_why, ct)

    # --- asset calls
    sw = {k: sleeve_weights(b, k, P) for k in held}
    everyone = [k for k in b.funds if (k, P) in b.lines]
    sret: dict[str, float | None] = {}
    for s in SLEEVES[:-1]:
        pool = held if s == "Indian equity" else everyone
        sret[s], _ = pooled_return(b, M, pool, lambda i, ln, s=s: sleeve(ln.asset_type, ln.name) == s)
    liquid = [r for i in {iid for k in everyone for (iid, _), ln in b.lines[(k, P)].items()
                          if ln.asset_type == "mf_unit" and _LIQUID.search(ln.name) and not _GOLD.search(ln.name)}
              if (r := b.ret(i, M)) is not None and abs(r) < 0.02]
    sret["Cash"] = st.median(liquid) if liquid else None
    aw = {s: mean(x[s] for x in sw.values()) for s in SLEEVES} if sw else {}
    eff, eff_txt, parts = {}, {}, {}
    why_a = {k: "portfolio not loaded" for k in funds if k not in held}
    missing = [s for s in SLEEVES if sret[s] is None and aw.get(s, 0) >= 0.5]
    if sw and not missing:
        tot = sum(aw[s] * (sret[s] or 0) for s in SLEEVES) / 100
        for k, x in sw.items():
            parts[k] = {s: (x[s] - aw[s]) * ((sret[s] if sret[s] is not None else tot) - tot) * 100 for s in SLEEVES}  # bps
            eff[k] = sum(parts[k].values())
            top = max(parts[k], key=lambda s: abs(parts[k][s]))
            eff_txt[k] = f"{eff[k]:+.0f} bps vs category, mostly {top.lower()} ({parts[k][top]:+.0f})"
    elif sw:
        why_a |= {k: "no price yet for " + ", ".join(missing) for k in held}
    put("asset_calls", percentile(eff, True, minp), eff_txt, why_a, eff)

    # --- cash calls for the screen: cash moved a lot in M-1, then stocks rose or fell in M
    for k in held:
        x0, x1 = sleeve_weights(b, k, prev_month(P)), sw[k]
        if x0 is None or sret["Indian equity"] is None:
            continue
        dc = x1["Cash"] - x0["Cash"]
        if abs(dc) >= R["cash_call_min_pct"]:
            ex = (sret["Indian equity"] - (sret["Cash"] or 0)) * 100
            calls[k].append({"kind": "cash", "name": "Cash", "month": P, "side": 1 if dc > 0 else -1, "size": abs(dc), "w": x1["Cash"], "w_prev": x0["Cash"],
                             "status": "RAISED" if dc > 0 else "DEPLOYED", "ret": sret["Indian equity"] * 100, "yardstick": (sret["Cash"] or 0) * 100,
                             "excess": -ex, "verdict": verdict(1 if dc > 0 else -1, -ex, R["deadband_pct"]),
                             "impact_bps": -dc * ex, "dq_pct": None, "stock": False, "instrument_id": None, "isin": None})
    for k in funds:
        calls[k].sort(key=lambda x: -abs(x["impact_bps"]))

    # --- sectors
    shares = {k: x for k in held if (x := sector_shares(b, k, P))}
    secs = sorted({s for x in shares.values() for s in x} - {UNKNOWN})
    sec_r, sec_n = {}, {}
    for s in secs:
        r, n = pooled_return(b, M, held, lambda i, ln, s=s: ln.asset_type in ("equity", "preference") and b.sectors.of(ln.isin).sector == s)
        if r is not None:
            sec_r[s], sec_n[s] = r, n
    se, se_txt = {}, {}
    if sec_r and sret["Indian equity"] is not None:
        eq = sret["Indian equity"]
        aws = {s: mean(x.get(s, 0) for x in shares.values()) for s in sec_r}
        for k, x in shares.items():
            p = {s: (x.get(s, 0) - aws[s]) * (sec_r[s] - eq) * 100 for s in sec_r}
            se[k] = sum(p.values())
            top = max(p, key=lambda s: abs(p[s]))
            more = "more" if x.get(top, 0) > aws[top] else "less"
            se_txt[k] = f"{se[k]:+.0f} bps, mostly {more} {top.replace('Nifty ', '')} than others ({p[top]:+.0f})"
    put("sector", percentile(se, True, minp), se_txt, {k: "portfolio not loaded" if k not in held else "no sector prices yet" for k in funds if k not in se}, se)

    # --- who caught it: the month's best sectors and stocks, and which funds owned most going in
    caught = {"sectors": [], "stocks": []}
    for s in sorted((s for s in sec_r if sec_n[s] >= 5), key=lambda s: -sec_r[s])[:3]:
        own = sorted(((x.get(s, 0), k) for k, x in shares.items()), reverse=True)
        caught["sectors"].append({"name": s.replace("Nifty ", ""), "ret": sec_r[s] * 100,
                                  "funds": [{"key": k, "name": funds[k]["name"], "w": w} for w, k in own[:3] if w > 0]})
    owners: dict[int, list[tuple[float, str, str]]] = defaultdict(list)
    for k in held:
        for (iid, leg), ln in b.lines[(k, P)].items():
            if leg == "long" and ln.asset_type in STOCK and ln.w >= 0.5:
                owners[iid].append((ln.w, k, ln.name))
    best = sorted(((r, iid) for iid in owners if (r := b.ret(iid, M)) is not None), reverse=True)[:5]
    for r, iid in best:
        own = sorted(owners[iid], reverse=True)
        caught["stocks"].append({"name": own[0][2], "ret": r * 100, "funds": [{"key": k, "name": funds[k]["name"], "w": w} for w, k, _ in own[:3]]})

    # --- put together
    rows = []
    for k, f in funds.items():
        scores = {p: raw[k][p]["score"] for p in PILLARS}
        tot = overall(scores, W, R["min_weight_scored"])
        sm = sleeve_weights(b, k, M)
        tr = trades(b, k, M, 0.0)
        rows.append({"key": k, **f, "overall": tot, "pillars": raw[k], "calls": calls[k], "chart_trades": chart[k],
                     "holdings_loaded": (k, M) in b.lines, "aum_cr": b.aum[(k, M)] / 1e7 if (k, M) in b.aum else None,
                     "asset_mix": sm, "asset_parts": parts.get(k), "attack": up.get(k),
                     "traded_pct": sum(x["size"] for x in tr) / 2 if tr is not None else None})
    rows.sort(key=lambda x: (x["overall"] is None, -(x["overall"] or 0), x["name"].casefold()))
    ranked = [x for x in rows if x["overall"] is not None]
    for i, x in enumerate(ranked, 1):
        x["rank"] = i if i == 1 or x["overall"] != ranked[i - 2]["overall"] else ranked[i - 2]["rank"]
    for x in rows:
        x["rank_of"] = len(ranked)
        if len(ranked) < minp:
            x["rank"] = None  # a ranking of three funds says nothing
        x.setdefault("rank", None)
    return {"category": category, "month": M, "calls_month": P, "weights": {p: W[p] / sum(W.values()) * 100 for p in PILLARS}, "labels": LABELS,
            "yardstick": None if yard is None else yard * 100, "yardstick_n": yard_n,
            "sleeve_returns": {s: None if v is None else v * 100 for s, v in sret.items()},
            "days": {"down": nd, "flat": nf, "up": nu}, "funds": rows, "caught": caught, "ungraded": ungraded,
            "disclaimer": cfg["disclaimer"]}
