"""`nps verify --month YYYY-MM`: the operator's verification report for one holdings month (CLAUDE.md §9).

Section 3 re-reads each sampled cell straight from the raw file by sheet + row + header label,
independently of the parser's output, so a parser bug shows up as a mismatch here.
"""

from __future__ import annotations

import html
import io
import json
import random
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import sqlalchemy as sa
from python_calamine import CalamineWorkbook

from nps import config
from nps.db import DB


def _d(x):
    return x if isinstance(x, date) or x is None else date.fromisoformat(str(x))


def _cr(paise) -> str:
    if paise is None:
        return "—"
    return f"{'−' if paise < 0 else ''}₹{abs(paise) / 1e9:,.2f} Cr"


def _pct(e6, dp=3) -> str:
    return "—" if e6 is None else f"{e6 / 1e6:.{dp}f}%"


def _raw_cells(path: Path, sheet: str, row: int) -> dict:
    """Independent read: find header labels in the first 20 rows, return the raw qty / value cells at `row`."""
    wb = CalamineWorkbook.from_filelike(io.BytesIO(path.read_bytes()))
    rows = wb.get_sheet_by_name(sheet).to_python()
    qcol = vcol = None
    unit = Decimal(1)
    for r in rows[:20]:
        for j, c in enumerate(r):
            s = str(c).strip().lower()
            if s.startswith("quantity") and qcol is None:
                qcol = j
            if "market" in s and "value" in s and vcol is None:
                vcol = j
                # the unit is stated in the header itself: lakh / lacs or crore
                unit = Decimal(100_000) if re.search(r"lacs?|lakhs?", s) else Decimal(10_000_000) if "crore" in s else Decimal(1)
        if qcol is not None and vcol is not None:
            break
    r = rows[row - 1]
    v = r[vcol] if vcol is not None and vcol < len(r) else None
    if isinstance(v, (int, float)):
        v = Decimal(repr(v)) * unit
    return {"q": r[qcol] if qcol is not None and qcol < len(r) else None, "v": v, "unit": unit,
            "text": " | ".join(str(c) for c in r if c not in ("", None))[:160]}


def build(db: DB, month: date) -> Path:
    t = db.t
    m = t.mart_holding_change
    with db.engine.connect() as c:
        files = c.execute(sa.select(t.portfolio_file, t.raw_file.c.path, t.raw_file.c.first_url)
                          .join(t.raw_file, t.raw_file.c.id == t.portfolio_file.c.raw_file_id)
                          .where(t.portfolio_file.c.month == month).order_by(t.portfolio_file.c.pf)).all()
        all_schemes = c.execute(sa.select(t.portfolio_file.c.scheme_key, t.portfolio_file.c.pf).distinct()).all()
        rows = c.execute(sa.select(m, t.instrument.c.name, t.instrument.c.isin, t.instrument.c.asset_type)
                         .join(t.instrument, t.instrument.c.instrument_id == m.c.instrument_id)
                         .where(m.c.month == month)).all()
        holds = c.execute(sa.select(t.holding, t.instrument.c.name, t.instrument.c.isin, t.instrument.c.asset_type,
                                    t.portfolio_file.c.sheet, t.raw_file.c.path, t.raw_file.c.first_url)
                          .join(t.instrument, t.instrument.c.instrument_id == t.holding.c.instrument_id)
                          .join(t.portfolio_file, t.portfolio_file.c.id == t.holding.c.source_file_id)
                          .join(t.raw_file, t.raw_file.c.id == t.portfolio_file.c.raw_file_id)
                          .where(t.holding.c.month == month)).all()
        unclassified = c.execute(sa.select(t.instrument_alias.c.source, t.instrument_alias.c.raw_name, t.instrument_alias.c.raw_isin)
                                 .where(t.instrument_alias.c.confidence == "unmapped")).all()
    rng = random.Random(month.toordinal())
    esc = html.escape

    # 1. coverage
    loaded_keys = {f.scheme_key for f in files if f.status == "loaded"}
    cov = []
    for f in files:
        chk = json.loads(f.checks_json) if f.checks_json else {}
        cov.append(f"<tr class='{'ok' if f.status == 'loaded' else 'fail'}'><td>{esc(f.pf)}</td><td>{esc(f.scheme_key or '')}</td>"
                   f"<td>{f.status}</td><td>{f.as_of or '—'}</td><td class=n>{f.rows or '—'}</td>"
                   f"<td class=n>{_pct(f.sum_weight_e6, 4)}</td><td class=n>{chk.get('sum_value_vs_aum_pct', '—')}%</td>"
                   f"<td class=n>{_cr(f.aum_paise)}</td><td class=n>{chk.get('mapped_pct', '—')}%</td>"
                   f"<td><a href='file://{esc(str(config.RAW_DIR / f.path))}'>raw file</a> · <a href='{esc(f.first_url)}'>original</a></td>"
                   f"<td>{esc(f.reason or '')}</td></tr>")
    for sk, pf in all_schemes:
        if not any(f.scheme_key == sk for f in files):
            cov.append(f"<tr class='warn'><td>{esc(pf)}</td><td>{esc(sk)}</td><td>missing</td><td colspan=8>no file for this month yet</td></tr>")

    # 2. top 10 per scheme
    top = []
    for sk in sorted(loaded_keys):
        hs = sorted((h for h in holds if h.scheme_key == sk), key=lambda h: -h.market_value_paise)[:10]
        top.append(f"<h3>{esc(sk)}</h3><table><tr><th>#</th><th>Holding</th><th>ISIN</th><th class=n>Shares</th><th class=n>Value</th><th class=n>% AUM (disclosed)</th><th>Source</th></tr>")
        for i, h in enumerate(hs, 1):
            top.append(f"<tr><td>{i}</td><td>{esc(h.name)}</td><td>{h.isin or '—'}</td><td class=n>{'—' if h.quantity_e3 is None else f'{h.quantity_e3 / 1000:,.0f}'}</td>"
                       f"<td class=n>{_cr(h.market_value_paise)}</td><td class=n>{_pct(h.pct_aum_e6, 4)}</td>"
                       f"<td><a href='file://{esc(str(config.RAW_DIR / h.path))}'>sheet “{esc(h.sheet)}”, row {h.source_row}</a></td></tr>")
        top.append("</table>")

    # 3. 20 random rows, re-read from the raw file
    sample = rng.sample(list(holds), min(20, len(holds)))
    cmp_rows, mism = [], 0
    for h in sorted(sample, key=lambda h: (h.scheme_key, h.source_row)):
        raw = _raw_cells(config.RAW_DIR / h.path, h.sheet, h.source_row)
        rv = raw["v"] if isinstance(raw["v"], Decimal) else None
        rq = None if raw["q"] in (None, "") or isinstance(raw["q"], str) else Decimal(repr(raw["q"])) if isinstance(raw["q"], float) else Decimal(str(raw["q"]))
        db_v = Decimal(h.market_value_paise) / 100
        db_q = None if h.quantity_e3 is None else Decimal(h.quantity_e3) / 1000
        ok_v = rv is not None and abs(rv - db_v) < Decimal("0.01")
        ok_q = db_q is None or (rq is not None and abs(rq - db_q) < Decimal("0.001"))
        ok = ok_v and ok_q
        mism += not ok
        cmp_rows.append(f"<tr class='{'' if ok else 'fail'}'><td>{esc(h.scheme_key.split(':')[0])}</td><td>{h.sheet} / {h.source_row}</td><td>{esc(h.name)}</td>"
                        f"<td class=n>{'—' if rq is None else f'{rq:,.3f}'}</td><td class=n>{'—' if db_q is None else f'{db_q:,.3f}'}</td>"
                        f"<td class=n>{'—' if rv is None else f'{rv:,.2f}'}</td><td class=n>{db_v:,.2f}</td><td>{'✓' if ok else '✗'}</td>"
                        f"<td class=m>{esc(raw['text'])}</td></tr>")

    # 4. biggest moves
    mv = sorted((r for r in rows if r.flow_paise is not None), key=lambda r: -abs(r.flow_paise))[:25]
    moves = [f"<tr><td>{esc(r.scheme_key.split(':')[0])}</td><td>{esc(r.name)}</td><td>{r.status}{' (from negligible)' if r.negligible_base else ''}{' *' if r.estimated else ''}</td>"
             f"<td class=n>{_cr(r.flow_paise)}</td><td class=n>{_cr(r.price_effect_paise)}</td>"
             f"<td class=n>{_cr(None if r.v_prev_paise is None else r.v_paise - r.v_prev_paise)}</td>"
             f"<td class=n>{_pct(r.w_prev_e6)} → {_pct(r.w_e6)}</td><td class=n>{_pct(r.passive_w_e6)}</td><td class=n>{'—' if r.active_dw_e6 is None else f'{r.active_dw_e6 / 1e6:+.3f} pp'}</td></tr>"
             for r in mv]

    # 5. quarantined / unmapped / estimated
    qrows = []
    for f in files:
        if f.status != "quarantined":
            continue
        chk = json.loads(f.checks_json) if f.checks_json else {}
        diag = "".join(f"<li>row {d['row']} {esc(d['name'])}: disclosed {d['disclosed_pct']}% vs value/AUM {d['value_over_aum_pct']}%</li>"
                       for d in chk.get("weight_diagnosis", []))
        qrows.append(f"<li><b>{esc(f.pf)} {esc(f.scheme_key or '')}</b>: {esc(f.reason or '')}{f'<ul>{diag}</ul>' if diag else ''}</li>")
    flagged = "".join(f"<li><b>{esc(f.pf)} {esc(f.scheme_key or '')}</b>: {esc(f.reason.removeprefix('loaded with flag: '))}<ul>"
                      + "".join(f"<li>row {d['row']} {esc(d['name'])}: disclosed {d['disclosed_pct']}% vs value/AUM {d['value_over_aum_pct']}%</li>"
                                for d in json.loads(f.checks_json or "{}").get("weight_diagnosis", [])) + "</ul></li>"
                      for f in files if f.status == "loaded" and (f.reason or "").startswith("loaded with flag"))
    est = [r for r in rows if r.estimated]
    estl = "".join(f"<li>{esc(r.scheme_key)} · {esc(r.name)} · {r.status}: {esc(r.notes or '')}</li>" for r in est)
    uncl = "".join(f"<li>{esc(u.source)}: {esc(u.raw_name)} {esc(u.raw_isin)}</li>" for u in unclassified)

    # 6. 30 popups for the operator
    pop = rng.sample([r for r in rows if r.v_paise and r.q_e3], min(30, len([r for r in rows if r.v_paise and r.q_e3])))
    pops = [f"<tr><td>{i}</td><td>{esc(r.scheme_key.split(':')[0])}</td><td>{esc(r.name)}</td><td>row {r.source_row}"
            f"{f' (prev row {r.prev_source_row})' if r.prev_source_row else ''}</td><td class=n>{'—' if r.price_e4 is None else f'₹{r.price_e4 / 1e4:,.2f}'}</td>"
            f"<td class=n>{r.q_e3 / 1000:,.0f}</td><td class=n>{'—' if r.q_prev_e3 is None else f'{r.q_prev_e3 / 1000:,.0f}'}</td>"
            f"<td class=n>{_cr(r.flow_paise)}</td><td>{r.status}</td>"
            f"<td><a href='http://127.0.0.1:8000/tracker?scheme={esc(r.scheme_key)}&month={month.isoformat()}'>open tracker</a></td></tr>"
            for i, r in enumerate(sorted(pop, key=lambda r: (r.scheme_key, r.source_row or 0)), 1)]

    stamp = datetime.now().astimezone().strftime("%d %b %Y %H:%M")
    out = config.REPORTS_DIR / f"verify_{month:%Y-%m}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Verify {month:%Y-%m}</title><style>
:root{{--bg:#fff;--fg:#16181d;--mute:#646a73;--line:#e4e6ea;--warn:#fff7e0;--fail:#fdecec}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111317;--fg:#e7e9ee;--mute:#9aa1ab;--line:#2a2e35;--warn:#3a3018;--fail:#3d1d1d}}}}
body{{background:var(--bg);color:var(--fg);font:13px/1.45 -apple-system,system-ui,sans-serif;margin:24px 16px;max-width:1300px}}
table{{border-collapse:collapse;width:100%;margin:6px 0 18px}}td,th{{border-bottom:1px solid var(--line);padding:4px 7px;text-align:left;vertical-align:top}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}tr.warn{{background:var(--warn)}}tr.fail{{background:var(--fail)}}.m{{color:var(--mute);font-size:11px}}a{{color:inherit}}
h2{{margin-top:28px}}
</style></head><body>
<h1>Verification report: holdings {month:%B %Y}</h1>
<p class=m>Built {stamp}. Reply “approved” or list problems. Approved months are frozen as golden fixtures in tests/golden/.</p>

<h2>1. Coverage</h2>
<table><tr><th>PF</th><th>Scheme</th><th>Status</th><th>As on</th><th class=n>Rows</th><th class=n>Σ weight</th><th class=n>Σ value / AUM</th><th class=n>AUM</th><th class=n>Mapped</th><th>Files</th><th>Reason</th></tr>{''.join(cov)}</table>

<h2>2. Top 10 holdings per loaded scheme</h2>{''.join(top) or '<p>No scheme loaded for this month.</p>'}

<h2>3. Twenty random rows: raw file cell vs database</h2>
<p>The raw values are re-read from the saved file by sheet, row and header label, independently of the parser, and converted with the unit printed in the value header (₹ lakh / crore for most mutual funds). {mism} mismatch(es).</p>
<table><tr><th>PF</th><th>Sheet / row</th><th>Holding</th><th class=n>Shares (file)</th><th class=n>Shares (DB)</th><th class=n>Value ₹ (file)</th><th class=n>Value ₹ (DB)</th><th></th><th>Raw row text</th></tr>{''.join(cmp_rows)}</table>

<h2>4. Biggest moves this month (flow ₹)</h2>
<p class=m>Flow = Δ shares × month-end price. Price effect = previous shares × price change. Flow + price effect = Δ value. Passive weight = last month's weight grown by the stock's return over the scheme's NAV return; active Δw = weight − passive weight. * = exit valued at last month's price.</p>
<table><tr><th>PF</th><th>Holding</th><th>Status</th><th class=n>Flow</th><th class=n>Price effect</th><th class=n>Δ value</th><th class=n>Weight</th><th class=n>Passive weight</th><th class=n>Active Δw</th></tr>{''.join(moves) or '<tr><td colspan=9>No changes computed for this month.</td></tr>'}</table>

<h2>5. Quarantined, unmapped and estimated</h2>
<ul>{''.join(qrows) or '<li>No quarantined files for this month.</li>'}</ul>
<p><b>Loaded with a flag</b> (operator rule of 24 Nov 2026: a weight gap explained by at most 3 cells that disagree with value ÷ AUM):</p><ul>{flagged or '<li>None.</li>'}</ul>
<p><b>Estimated values this month:</b></p><ul>{estl or '<li>None.</li>'}</ul>
<p><b>Unclassified instruments (all months):</b></p><ul>{uncl or '<li>None.</li>'}</ul>

<h2>6. Thirty popups to check (M3 gate)</h2>
<p>For each row: open the tracker, hover the holding, and check price, shares and flow against the source file row shown in the popup. Zero mismatches passes the gate; any mismatch becomes a test fixture and a fix.</p>
<table><tr><th>#</th><th>PF</th><th>Holding</th><th>Source row</th><th class=n>Price</th><th class=n>Shares</th><th class=n>Prev shares</th><th class=n>Flow</th><th>Status</th><th></th></tr>{''.join(pops)}</table>
</body></html>""", encoding="utf-8")
    return out
