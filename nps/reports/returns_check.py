"""M1 gate report: our returns vs NPS Trust's published scheme returns.

NPS Trust's "Returns under NPS" page (weekly-snapshot-nps-schemes) shows, per category and period,
each PF's return to 2 decimals, "as on" a stated date. We fetch every category × period, keep the
raw responses, and compare with mart_variant_return rounded half-up to 2 decimals.
"""

from __future__ import annotations

import html
import json
import random
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from urllib.parse import urlencode

import sqlalchemy as sa
from selectolax.lexbor import LexborHTMLParser

from nps import config, raw_store
from nps.db import DB
from nps.http import PoliteClient
from nps.sources import npst

YEARS = {"1": "1Y", "3": "3Y", "5": "5Y", "7": "7Y", "10": "10Y", "inception": "SI"}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


@dataclass
class Cmp:
    category: str
    period: str
    pf_label: str
    theirs: Decimal | None
    code: str | None
    ours: Decimal | None
    start_date: date | None
    uses_link: bool
    status: str  # match | mismatch | ours_missing | theirs_missing
    url: str


def discover_categories(client: PoliteClient) -> tuple[dict[str, str], date | None]:
    cats: dict[str, str] = {}
    as_on = None
    for sec in npst.SECTORS:
        r = client.get(npst.RETURNS_PAGE + "?" + urlencode({"scheme_sector_data": sec}))
        r.raise_for_status()
        tree = LexborHTMLParser(r.text)
        for o in tree.css("select#edit-category-wrapper-scheme-category-data option"):
            v = o.attributes.get("value")
            if v:
                cats[v] = re.sub(r"\s+", " ", o.text(strip=True))
        m = re.search(r"Returns as on (\d{1,2})(?:st|nd|rd|th)? (\w+),? (\d{4})", r.text)
        if m and m.group(2).lower() in MONTHS:
            as_on = date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    return cats, as_on


def _pf_matches(chart_name: str, pf_short: str, pf_name: str) -> bool:
    c = chart_name.upper()
    return c in pf_short.upper().split() or c in pf_name.upper().replace(".", " ").split()


def _round2(e4: int) -> Decimal:
    return (Decimal(e4) / Decimal(10_000)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build(db: DB, client: PoliteClient, progress=None) -> tuple[Path, dict]:
    cats, as_on = discover_categories(client)
    t = db.t
    m = t.mart_variant_return
    with db.engine.connect() as c:
        our_as_of = c.execute(sa.select(sa.func.max(m.c.as_of))).scalar()
        variants = c.execute(
            sa.select(t.variant.c.code, t.variant.c.short_label, t.pension_fund.c.short_name, t.pension_fund.c.name)
            .join(t.scheme, t.scheme.c.scheme_key == t.variant.c.scheme_key)
            .join(t.pension_fund, t.pension_fund.c.pfm_id == t.scheme.c.pfm_id)).all()
        rets = {(r.code, r.period): r for r in c.execute(sa.select(m).where(m.c.as_of == our_as_of))}
    our_as_of = our_as_of if isinstance(our_as_of, date) else date.fromisoformat(str(our_as_of))
    by_label: dict[str, list] = {}
    for v in variants:
        if v.short_label:
            by_label.setdefault(v.short_label, []).append(v)

    results: list[Cmp] = []
    jobs = [(cid, label, y) for cid, label in cats.items() for y in YEARS]
    for i, (cid, label, y) in enumerate(jobs, 1):
        if progress:
            progress(i, len(jobs), f"{label} {YEARS[y]}")
        url = npst.BASE + "weekly-graphs-details?" + urlencode({"graphchan": cid, "wyear": y})
        resp = client.get(url)
        raw_store.store(db, "npst_returns", resp)
        body = resp.text.split("###", 1)[0].strip()
        theirs = json.loads(body) if body.startswith("[") else []
        period = YEARS[y]
        cands = by_label.get(label, [])
        seen_codes = set()
        for item in theirs:
            name = str(item.get("name", ""))
            if name.lower() == "benchmark":
                continue
            val = item.get("y")
            their_v = None if val is None else Decimal(str(val))
            match = [v for v in cands if _pf_matches(name, v.short_name or "", v.name)]
            if len(match) != 1:
                results.append(Cmp(label, period, name, their_v, None, None, None, False, "ours_missing", url))
                continue
            v = match[0]
            seen_codes.add(v.code)
            r = rets.get((v.code, period))
            ours = None if r is None or r.ret_e4 is None else _round2(r.ret_e4)
            if ours is None:
                status = "ours_missing"
            else:
                status = "match" if their_v is not None and ours == their_v else "mismatch"
            results.append(Cmp(label, period, name, their_v, v.code, ours,
                               None if r is None else r.start_date, bool(r and r.uses_link), status, url))
        for v in cands:
            r = rets.get((v.code, period))
            if v.code not in seen_codes and r is not None and r.ret_e4 is not None:
                results.append(Cmp(label, period, v.short_name or v.name, None, v.code, _round2(r.ret_e4),
                                   r.start_date, bool(r.uses_link), "theirs_missing", url))

    counts = {s: sum(x.status == s for x in results) for s in ("match", "mismatch", "ours_missing", "theirs_missing")}
    path = config.REPORTS_DIR / f"m1_returns_check_{our_as_of.isoformat()}.html"
    _write_html(path, results, counts, as_on, our_as_of)
    return path, {"nps_trust_as_on": as_on, "our_as_of": our_as_of, **counts}


def _write_html(path: Path, results: list[Cmp], counts: dict, as_on: date | None, ours: date) -> None:
    def row(x: Cmp) -> str:
        cls = {"match": "", "mismatch": "fail", "ours_missing": "warn", "theirs_missing": "warn"}[x.status]
        diff = "" if (x.ours is None or x.theirs is None) else f"{x.ours - x.theirs:+.2f}"
        return (f"<tr class='{cls}'><td>{html.escape(x.category)}</td><td>{x.period}</td><td>{html.escape(x.pf_label)}</td>"
                f"<td>{x.code or ''}</td><td class='n'>{'' if x.theirs is None else f'{x.theirs:.2f}'}</td>"
                f"<td class='n'>{'' if x.ours is None else f'{x.ours:.2f}'}</td><td class='n'>{diff}</td>"
                f"<td>{x.start_date or ''}{' †' if x.uses_link else ''}</td><td>{x.status.replace('_', ' ')}</td>"
                f"<td><a href='{html.escape(x.url)}'>NPS Trust data</a></td></tr>")

    head = ("<tr><th>Category</th><th>Period</th><th>PF</th><th>Code</th><th>NPS Trust %</th><th>Ours %</th>"
            "<th>Diff</th><th>Our start date</th><th>Status</th><th>Source</th></tr>")
    rng = random.Random(ours.toordinal())
    comparable = [x for x in results if x.status in ("match", "mismatch") and x.period in ("1Y", "3Y", "5Y")]
    sample = sorted(rng.sample(comparable, min(20, len(comparable))), key=lambda x: (x.category, x.pf_label, x.period))
    problems = [x for x in results if x.status != "match"]
    same_day = as_on == ours
    stamp = datetime.now().astimezone().strftime("%d %b %Y %H:%M")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>M1 returns check</title><style>
:root{{--bg:#fff;--fg:#16181d;--mute:#646a73;--line:#e4e6ea;--warn:#fff7e0;--fail:#fdecec;--ok:#e9f7ef}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111317;--fg:#e7e9ee;--mute:#9aa1ab;--line:#2a2e35;--warn:#3a3018;--fail:#3d1d1d;--ok:#16301f}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 -apple-system,system-ui,sans-serif;margin:24px 16px;max-width:1200px}}
table{{border-collapse:collapse;width:100%;margin:8px 0 24px}}td,th{{border-bottom:1px solid var(--line);padding:5px 8px;text-align:left}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}tr.warn{{background:var(--warn)}}tr.fail{{background:var(--fail)}}
.m{{color:var(--mute)}}.box{{padding:10px 14px;border-radius:6px;background:var(--ok);display:inline-block}}
.box.bad{{background:var(--fail)}}a{{color:inherit}}details summary{{cursor:pointer;margin:8px 0}}
</style></head><body>
<h1>M1 gate: returns vs NPS Trust</h1>
<p class="m">Built {stamp}. NPS Trust page says returns as on <b>{as_on or 'unknown'}</b>; our data as of <b>{ours}</b>
{'(same day)' if same_day else '<b style="color:#c0312b">(DIFFERENT DAY: comparisons are not like for like)</b>'}.</p>
<p class="box {'bad' if counts['mismatch'] else ''}"><b>{counts['match']}</b> match · <b>{counts['mismatch']}</b> mismatch ·
{counts['ours_missing']} we have no number · {counts['theirs_missing']} NPS Trust shows none</p>
<p>Rule: our return is rounded half-up to 2 decimals and must equal NPS Trust's figure exactly.
Returns up to 1 year are absolute; longer periods are annualised on actual days, (end/start)^(365/days) − 1.
† = the start NAV comes from the predecessor code (NPS Trust publishes the same joined history).</p>

<h2>Your spot check: 20 random rows (1Y / 3Y / 5Y)</h2>
<p class="m">Open <a href="https://npstrust.org.in/weekly-snapshot-nps-schemes">NPS Trust → Returns under NPS</a>, choose the sector and
category, click the period, and hover the PF's bar. It should show the "NPS Trust %" value; "Ours %" is what our app shows.</p>
<table>{head}{''.join(row(x) for x in sample)}</table>

<h2>Everything that did not match ({len(problems)})</h2>
<table>{head}{''.join(row(x) for x in problems) or '<tr><td colspan=10>None</td></tr>'}</table>

<details><summary>All {len(results)} comparisons</summary><table>{head}{''.join(row(x) for x in results)}</table></details>
</body></html>""", encoding="utf-8")
