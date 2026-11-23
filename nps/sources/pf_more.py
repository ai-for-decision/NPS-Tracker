"""Adapters for ICICI, DSP and Axis pension funds (see sources/<pf>.yaml). Discovery only; no file URLs hardcoded.

Each discover(client, months) returns newest-first FileRef with the month known from the listing.
ICICI's links are presigned S3 URLs that expire in 15 minutes: fetch them straight after discovery.
"""

from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urljoin

from nps.http import PoliteClient
from nps.sources.pf_common import FileRef, parse_month

MON = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _back(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    return date(y, m + 1, 1)


# ------------------------------------------------------------------ ICICI
ICICI_API = "https://api.icicipension.in/get_check/portfolio/{mon}/{year}"


def discover_icici(client: PoliteClient, months: int, today: date | None = None) -> list[FileRef]:
    today = today or date.today()
    refs = []
    for i in range(1, months + 4):  # the current month is never published yet; look back a few extra
        m = _back(today.replace(day=1), i)
        resp = client.get(ICICI_API.format(mon=MON[m.month - 1], year=m.year))  # robots.txt: none on the API host
        if resp.status_code != 200:
            continue
        for it in resp.json().get("data", []):
            att = (((it.get("attributes") or {}).get("Scheme_Details") or {}).get("data") or {}).get("attributes") or {}
            if att.get("url"):
                refs.append(FileRef("icici", att["url"], att.get("name", ""), m))
        if len(refs) >= months:
            break
    return refs[:months]


# ------------------------------------------------------------------ DSP
DSP_BASE = "https://www.dsppension.com/"


def discover_dsp(client: PoliteClient, months: int) -> list[FileRef]:
    resp = client.post(urljoin(DSP_BASE, "fetch-disclosure-type-data"), data={"title": "Portfolio Disclosure"},
                       headers={"X-Requested-With": "XMLHttpRequest", "Referer": urljoin(DSP_BASE, "public-disclosures")})
    resp.raise_for_status()
    html = json.loads(resp.text)
    seen: dict[date, FileRef] = {}
    for href, text in re.findall(r'href="([^"]+?\.xlsx)"[^>]*>\s*(.*?)\s*</a>', html, re.S):
        title = re.sub(r"<[^>]+>|\s+", " ", text).strip()
        mo = parse_month(title.replace("Janaury", "January"))
        if mo and title.lower().startswith("portfolio disclosure") and mo not in seen:
            seen[mo] = FileRef("dsp", urljoin(DSP_BASE, href), title, mo)
    return [seen[m] for m in sorted(seen, reverse=True)][:months]


# ------------------------------------------------------------------ Axis
AXIS_API = "https://www.axispensionfund.com/wordpress/wp-json/wp/v2/portfolio_reports/?per_page=100"


def discover_axis(client: PoliteClient, months: int) -> list[FileRef]:
    resp = client.get(AXIS_API)
    resp.raise_for_status()
    seen: dict[date, FileRef] = {}
    for it in resp.json():
        acf = it.get("acf") or {}
        url, y, m = acf.get("pdf_report"), acf.get("year"), acf.get("month")
        if url and str(y).isdigit() and str(m).isdigit() and re.search(r"\.xlsx?$", url, re.I):
            mo = date(int(y), int(m), 1)
            seen.setdefault(mo, FileRef("axis", url, url.rsplit("/", 1)[-1], mo))
    return [seen[m] for m in sorted(seen, reverse=True)][:months]
