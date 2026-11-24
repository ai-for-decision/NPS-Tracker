"""Look-through (A2): what an investor effectively owns through several schemes. One definition.

For an investment of A_s rupees in scheme s, and scheme weight w_si (% of AUM, value / AUM):
    exposure_i = sum_s A_s x w_si / 100            (rupees in company / line i)
    share_i    = exposure_i / sum_s A_s x 100      (% of the investor's money)
Amounts are held fixed across months, so month-to-month changes show only what the fund managers did
(trading plus price drift), not new money from the investor. Months are those in which every chosen
scheme is loaded (same-month rule, C7).
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal


def exposures(amounts: dict[str, Decimal], weights: dict[str, dict[int, Decimal]]) -> dict[int, dict]:
    """{instrument: {"rupees": Decimal, "by_scheme": {scheme: rupees}}}; weights are % of AUM per scheme."""
    out: dict[int, dict] = defaultdict(lambda: {"rupees": Decimal(0), "by_scheme": {}})
    for s, amt in amounts.items():
        for i, w in weights.get(s, {}).items():
            r = amt * w / 100
            if r == 0:
                continue
            out[i]["rupees"] += r
            out[i]["by_scheme"][s] = out[i]["by_scheme"].get(s, Decimal(0)) + r
    return dict(out)


def concentration(shares_pct: list[Decimal]) -> dict:
    s = sorted(shares_pct, reverse=True)
    return {"top10": sum(s[:10], Decimal(0)), "hhi": sum((x * x for x in s), Decimal(0)), "count": len(s)}
