"""NPS Trust NAV source: discovery + fetch.

How the site works (found 24 Nov 2026, see sources/npst.yaml):
- The "Returns under NPS" page links the all-schemes daily NAV download (latest day only).
- Its scheme-wise download takes query parameters that the page's own JS (themes/nps/js/general.js)
  builds: navcatdataxls=<PFM id>, navyearselxls=<all | 12 | 'YYYY-MM-DD@YYYY-MM-DD'>, navsubdataxls=<scheme code>.
- `autogetdata` returns the clean variant labels per PFM and sector as JSON.
Links are discovered from the page; only the parameter names come from the site's JS.
"""

from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urlencode, urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from nps.http import PoliteClient

BASE = "https://npstrust.org.in/"
RETURNS_PAGE = urljoin(BASE, "weekly-snapshot-nps-schemes")
SECTORS = ("government-sector", "non-government-sector")


class DiscoveryError(RuntimeError):
    pass


def discover(client: PoliteClient) -> dict:
    """Find the NAV download links and the PFM list on the Returns page."""
    resp = client.get(RETURNS_PAGE)
    resp.raise_for_status()
    tree = HTMLParser(resp.text)
    daily = history = None
    for a in tree.css("a[href]"):
        href = a.attributes.get("href") or ""
        if re.search(r"/nav-report-excel$", href):
            daily = urljoin(BASE, href)
        elif re.search(r"/scheme-wise-nav-report-excel$", href):
            history = urljoin(BASE, href)
    pfms = {
        o.attributes.get("value"): o.text(strip=True)
        for o in tree.css("select#edit-nav-category-data option")
        if (o.attributes.get("value") or "").startswith("PFM")
    }
    if not daily or not history or not pfms:
        raise DiscoveryError(f"NAV links or PFM list not found (daily={daily}, history={history}, pfms={len(pfms)})")
    return {"daily_url": daily, "history_url": history, "pfms": pfms}


def history_url(base: str, pfm_id: str, code: str, start: date | None = None, end: date | None = None) -> str:
    period = "all" if start is None else f"{start.isoformat()}@{(end or date.today()).isoformat()}"
    return base + "?" + urlencode({"navcatdataxls": pfm_id, "navyearselxls": period, "navsubdataxls": code}, safe="@")


def variant_labels_url(pfm_id: str, sector: str) -> str:
    return urljoin(BASE, "autogetdata") + "?" + urlencode(
        {"catdata": pfm_id, "get_yearsel": "12", "getFromd": "", "getTod": "", "navsub": "", "navsector": sector}
    )


def parse_variant_labels(text: str) -> dict[str, str]:
    """{code: 'SCHEME E - TIER I POP', ...} from an autogetdata response ('{json}&&<selected>')."""
    body = text.split("&&", 1)[0].strip()
    if not body.startswith("{"):
        return {}
    data = json.loads(body)
    return {k: re.sub(r"\s+", " ", v).strip() for k, v in data.items() if re.fullmatch(r"SM\d{6}", k)}
