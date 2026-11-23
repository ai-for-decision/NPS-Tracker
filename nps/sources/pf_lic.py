"""LIC Pension Fund portfolio adapter (see sources/lic.yaml).

Listing: static HTML table, 10 files per page, newest first, paginated with ?page=N.
Titles name the scheme only ("E TIER 1 Scheme"); the month is read from inside the file.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser

from nps.http import PoliteClient
from nps.sources.pf_common import FileRef

PF = "lic"
LISTING = "https://www.licpensionfund.in/index.php/public-disclosures/portfolio-disclosures"
SCHEME_TITLES = {"E_TIER_I": re.compile(r"^\s*E\s*TIER\s*(1|I|One)\s*Scheme\s*$", re.I)}


def list_page(client: PoliteClient, page: int) -> list[tuple[str, str]]:
    """[(title, absolute file url)] on one listing page."""
    url = LISTING if page == 1 else f"{LISTING}?page={page}"
    resp = client.get(url)
    resp.raise_for_status()
    out = []
    for tr in LexborHTMLParser(resp.text).css("tr"):
        tds = tr.css("td")
        links = [a.attributes.get("href") for a in tr.css("a[href]")]
        files = [h for h in links if h and re.search(r"\.(xlsx?|pdf)$", h, re.I)]
        if len(tds) >= 2 and files:
            out.append((re.sub(r"\s+", " ", tds[1].text(strip=True)), urljoin(str(resp.url), files[0])))
    return out


def discover(client: PoliteClient, scheme: str = "E_TIER_I", max_pages: int = 8) -> list[FileRef]:
    """Newest-first file refs for one scheme across the first `max_pages` listing pages."""
    pat = SCHEME_TITLES[scheme]
    refs: list[FileRef] = []
    for page in range(1, max_pages + 1):
        rows = list_page(client, page)
        if not rows:
            break
        refs += [FileRef(PF, url, title, None) for title, url in rows if pat.match(title)]
    return refs
