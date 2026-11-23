"""Mutual-fund small-cap demo: 5 funds whose monthly portfolios are plain links on the AMC's page.

Pages come from AMFI's "Portfolio Disclosure" directory (amc_monthly_portfolio_disclosure). Files are
found by pattern on each page; the month is read from the link where it is written there, and is
always confirmed from the file itself by the parser.

NAV history comes from mfapi.in (a free mirror of AMFI data; AMFI's own history download is no longer
a file). Every NAV load is checked against AMFI's NAVAll.txt for the latest common date; a mismatch
stops the load.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser

from nps.http import PoliteClient
from nps.sources.pf_common import FileRef, parse_month

NAVALL = "https://portal.amfiindia.com/spages/NAVAll.txt"
MFAPI = "https://api.mfapi.in/mf/{code}"


@dataclass(frozen=True)
class Fund:
    key: str  # raw source / alias namespace, e.g. mf_nippon
    manager_id: str  # pension_fund.pfm_id (fund-manager table; <=10 chars)
    amc: str
    short: str
    amfi_code: str  # Direct Plan - Growth
    page: str
    link: re.Pattern
    scheme: re.Pattern


FUNDS = [
    Fund("mf_nippon", "MFNIPPON", "Nippon India Mutual Fund", "Nippon India", "118778",
         "https://mf.nipponindiaim.com/investor-service/downloads/factsheet-portfolio-and-other-disclosures",
         re.compile(r"NIMF-MONTHLY-PORTFOLIO-\d{2}-[A-Za-z]{3}-\d{2}\.xlsx?$", re.I), re.compile(r"^Nippon India Small Cap Fund", re.I)),
    Fund("mf_helios", "MFHELIOS", "Helios Mutual Fund", "Helios", "153912",
         "https://www.heliosmf.in/portfolio-disclosure/",
         re.compile(r"helios-small-cap-fund-monthly-portfolio-as-on-.*\.xlsx?$", re.I), re.compile(r"Helios Small Cap Fund", re.I)),
    Fund("mf_baroda", "MFBARODA", "Baroda BNP Paribas Mutual Fund", "Baroda BNP Paribas", "152128",
         "https://www.barodabnpparibasmf.in/downloads/monthly-portfolio-scheme",
         re.compile(r"BOBBNPMF_Monthly_Portfolio_\d{2}-\d{2}-\d{4}_\d+\.xlsx?$", re.I), re.compile(r"^Baroda BNP Paribas Small Cap Fund", re.I)),
    Fund("mf_quantum", "MFQUANTUM", "Quantum Mutual Fund", "Quantum", "152107",
         "https://www.quantumamc.com/portfolio/combined/-1/1/0/0",
         re.compile(r"/FileCDN/FactSheet/[0-9a-f-]+\.xlsx$", re.I), re.compile(r"^Quantum Small Cap Fund", re.I)),
    Fund("mf_groww", "MFGROWW", "Groww Mutual Fund", "Groww", "154063",
         "https://growwmf.in/statutory-disclosure/portfolio",
         re.compile(r"Monthly%20Portfolio-.*\.xlsx$", re.I), re.compile(r"\bGroww Small Cap Fund\b", re.I)),
]
BY_KEY = {f.key: f for f in FUNDS}


def _month_from(text: str) -> date | None:
    m = re.search(r"(\d{2})-(\d{2})-(\d{4})", text)  # Baroda: 31-10-2026
    if m:
        return date(int(m.group(3)), int(m.group(2)), 1)
    return parse_month(text)


def discover(client: PoliteClient, f: Fund, months: int) -> list[FileRef]:
    resp = client.get(f.page)
    resp.raise_for_status()
    seen: dict = {}
    for a in LexborHTMLParser(resp.text).css("a[href]"):
        href = a.attributes.get("href") or ""
        if not f.link.search(href):
            continue
        url = urljoin(str(resp.url), href)
        text = re.sub(r"\s+", " ", a.text(strip=True))
        if f.key == "mf_quantum" and not re.search(r"All Funds", text, re.I):
            continue
        mo = _month_from(f"{text} {href.replace('%20', ' ')}")
        key = mo or url
        seen.setdefault(key, FileRef(f.key, url, text, mo))
    dated = sorted((r for r in seen.values() if r.month), key=lambda r: r.month, reverse=True)
    undated = [r for r in seen.values() if not r.month]
    return (dated + undated)[:months]


def amfi_latest_navs(text: str) -> dict[str, tuple[date, str]]:
    """{scheme code: (date, nav text)} from NAVAll.txt (8 fields: code;isin;isin2;name;plan;option;nav;date)."""
    out = {}
    for line in text.splitlines():
        f = line.strip().split(";")
        if len(f) == 8 and f[0].isdigit():
            try:
                out[f[0]] = (datetime.strptime(f[7].strip(), "%d-%b-%Y").date(), f[6].strip())
            except ValueError:
                continue
    return out


def amfi_scheme_names(text: str, codes: set[str]) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        f = line.strip().split(";")
        if len(f) == 8 and f[0] in codes:
            out[f[0]] = f"{f[3]} - {f[4]} - {f[5]}"
    return out
