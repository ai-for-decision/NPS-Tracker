"""M2 report: one row per pension fund from sources/<pf>.yaml, with a link to the saved raw file."""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

import yaml

from nps import config

FIELDS = ["isin", "quantity", "market_value", "pct_portfolio", "industry", "rating"]
ORDER = ["lic", "aditya_birla", "icici", "dsp", "axis", "tata", "sbi", "uti", "kotak", "hdfc", "max_life"]


def _icon(v) -> str:
    s = str(v).lower()
    if s.startswith("yes") or s == "true" or s.startswith("ok"):
        return "✅"
    if s.startswith("no") or s.startswith("blocked"):
        return "❌"
    return "⚠️"


def build() -> Path:
    src = config.ROOT / "sources"
    rows = []
    for key in ORDER:
        p = src / f"{key}.yaml"
        if not p.exists():
            continue
        d = yaml.safe_load(p.read_text())
        status = str(d.get("status", "?"))
        fields = d.get("fields") or {}
        raw = d.get("latest_fetched")
        raw_link = ""
        if raw:
            rel = str(raw).split(" ")[0]
            # yaml stores an abbreviated name; find the real file under data/raw/pf_<key>/
            files = sorted((config.RAW_DIR / f"pf_{key}").rglob("*.xls*")) if (config.RAW_DIR / f"pf_{key}").exists() else []
            if files:
                raw_link = f'<a href="file://{html.escape(str(files[-1]))}">{html.escape(files[-1].name[:12])}…{files[-1].suffix}</a>'
            else:
                raw_link = html.escape(rel)
        cells = "".join(f"<td>{_icon(fields.get(f)) if fields else '—'}</td>" for f in FIELDS)
        js = d.get("needs_js")
        rows.append(
            f"<tr class='{'ok' if _icon(status)=='✅' else 'fail' if _icon(status)=='❌' else 'warn'}'>"
            f"<td><b>{html.escape(key)}</b><br><span class='m'>{html.escape(str(d.get('pfm_id', '')))}</span></td>"
            f"<td>{_icon(status)} {html.escape(status)}</td>"
            f"<td>{html.escape(str(d.get('discovery') or d.get('finding') or ''))[:260]}</td>"
            f"<td>{html.escape(str(d.get('format', '—')))[:120]}</td>"
            f"<td>{'—' if js is None else ('⚠️ yes' if js is True or str(js).lower().startswith('yes') else '✅ no')}</td>"
            f"{cells}<td>{html.escape(str(d.get('history', '—')))[:120]}</td><td>{raw_link}</td>"
            f"<td><a href='{html.escape(str(d.get('page', '')))}'>page</a></td></tr>"
        )
    head = ("<tr><th>PF</th><th>Status</th><th>How links are found / finding</th><th>Format</th><th>JS needed</th>"
            + "".join(f"<th>{f.replace('_', ' ')}</th>" for f in FIELDS)
            + "<th>History</th><th>Raw file (E Tier I, Oct 2026)</th><th>Source</th></tr>")
    out = config.REPORTS_DIR / "source_coverage.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%d %b %Y %H:%M")
    out.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Source coverage</title><style>
:root{{--bg:#fff;--fg:#16181d;--mute:#646a73;--line:#e4e6ea;--warn:#fff7e0;--fail:#fdecec}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111317;--fg:#e7e9ee;--mute:#9aa1ab;--line:#2a2e35;--warn:#3a3018;--fail:#3d1d1d}}}}
body{{background:var(--bg);color:var(--fg);font:13px/1.45 -apple-system,system-ui,sans-serif;margin:24px 16px}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}}
tr.warn{{background:var(--warn)}}tr.fail{{background:var(--fail)}}.m{{color:var(--mute)}}a{{color:inherit}}
</style></head><body><h1>M2: source coverage (E Tier I)</h1>
<p class="m">Built {stamp} from sources/*.yaml. Each ✅ PF's latest E Tier I file was fetched live and saved under data/raw/ (link opens it).</p>
<table>{head}{''.join(rows)}</table>{_mf_section(src)}</body></html>""", encoding="utf-8")
    return out


def _mf_section(src: Path) -> str:
    """Small-cap mutual funds: one row per AMC from sources/mf_smallcap.yaml (demo)."""
    f = src / "mf_smallcap.yaml"
    if not f.exists():
        return ""
    amcs = yaml.safe_load(f.read_text()).get("amcs", [])
    order = {"loaded": 0, "static": 1, "needs": 2, "blocked": 3}
    amcs.sort(key=lambda a: (order.get(a["status"].split()[0], 9), a["amc"]))
    cls = lambda st: "ok" if st.startswith("loaded") else "fail" if st.startswith("blocked") else "warn"
    body = "".join(f"<tr class='{cls(a['status'])}'><td>{html.escape(a['amc'])}</td><td>{_icon('ok' if a['status'].startswith('loaded') else 'blocked' if a['status'].startswith('blocked') else 'x')} "
                   f"{html.escape(a['status'])}</td></tr>" for a in amcs)
    return ("<h2>Small-cap mutual funds (demo)</h2><p class='m'>36 small-cap funds per AMFI. Page links from AMFI's Portfolio Disclosure "
            "directory. Loaded funds go through the same parser checks and load gates as the pension funds.</p>"
            f"<table><tr><th>AMC</th><th>Status</th></tr>{body}</table>")
