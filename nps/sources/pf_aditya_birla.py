"""Aditya Birla Sun Life Pension Fund portfolio adapter (see sources/aditya_birla.yaml).

Listing: static HTML on /public-disclosure; links titled "Monthly Portfolio Reports[:] <Month> <YYYY>".
One workbook per month with a sheet per scheme (Port_E1 = E Tier I).
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser

from nps.http import PoliteClient
from nps.sources.pf_common import FileRef, parse_month

PF = "aditya_birla"
LISTING = "https://pensionfund.adityabirlacapital.com/public-disclosure"
TITLE = re.compile(r"^\s*Monthly Portfolio Reports?\s*:?\s*", re.I)


def discover(client: PoliteClient) -> list[FileRef]:
    """All monthly portfolio workbooks on the page, newest month first. Titles without a month are skipped."""
    resp = client.get(LISTING)
    resp.raise_for_status()
    seen: dict = {}
    for a in LexborHTMLParser(resp.text).css("a[href]"):
        title = re.sub(r"\s+", " ", a.text(strip=True))
        href = a.attributes.get("href") or ""
        if not TITLE.match(title) or not re.search(r"\.xlsx?$", href, re.I):
            continue
        month = parse_month(TITLE.sub("", title))
        if month and month not in seen:
            seen[month] = FileRef(PF, urljoin(str(resp.url), href), title, month)
    return [seen[m] for m in sorted(seen, reverse=True)]
