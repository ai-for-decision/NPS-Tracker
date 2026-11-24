"""Mutual funds: one adapter per AMC, schemes from sources/mf_universe.yaml + AMFI (see mf_universe.py).

Pages come from AMFI's "Portfolio Disclosure" directory (amc_monthly_portfolio_disclosure). Each adapter says how
the AMC publishes its month-end portfolio:
- "all":        one workbook per month with a sheet per scheme (Nippon, Groww, Quantum, Baroda, PPFAS)
- "zip":        one zip per month holding the workbooks (DSP)
- "per_scheme": one file per scheme per month; the link must name the scheme (Helios, Union)
The month is read from the link where it is written there and always confirmed from the file by the parser.
The scheme's sheet is found by its name (name_pattern), never by position.

NAV history comes from mfapi.in (a free mirror of AMFI data), once per fund; daily NAVs after that come from
AMFI's NAVAll.txt. Every mirror load is checked against AMFI for the latest common date; a mismatch stops it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import unquote, urljoin

from selectolax.lexbor import LexborHTMLParser

from nps.http import PoliteClient
from nps.sources.pf_common import MONTHS, FileRef, parse_month

NAVALL = "https://portal.amfiindia.com/spages/NAVAll.txt"
MFAPI = "https://api.mfapi.in/mf/{code}"


@dataclass(frozen=True)
class Amc:
    key: str  # raw source / alias namespace, e.g. mf_nippon
    manager_id: str  # pension_fund.pfm_id (<=10 chars)
    amfi_name: str  # as in AMFI NAVAll / mf_universe.yaml
    short: str
    page: str
    link: re.Pattern  # month-end portfolio file links
    mode: str = "all"  # all | zip | per_scheme
    text: re.Pattern | None = None  # optional filter on the link text
    notes: str = ""
    lister: str | None = None  # name of a list function below, for sites that fill their list with a data call


@dataclass(frozen=True)
class SchemeRef:
    """One fund we follow: AMC adapter + AMFI scheme."""
    amc: Amc
    name: str  # AMFI base name, e.g. "Axis Focused Fund"
    family: str  # name without the brand, e.g. "Focused Fund" (scheme_key = <manager>:<family>)
    category: str  # tag, e.g. "Focused"
    amfi_code: str  # Direct Plan - Growth

    @property
    def scheme_key(self) -> str:
        return f"{self.amc.manager_id}:{self.family}"

    @property
    def pattern(self) -> re.Pattern:
        return name_pattern(self.name)


ADAPTERS = [
    Amc("mf_nippon", "MFNIPPON", "Nippon India Mutual Fund", "Nippon India",
        "https://mf.nipponindiaim.com/investor-service/downloads/factsheet-portfolio-and-other-disclosures",
        re.compile(r"NIMF-MONTHLY-PORTFOLIO-\d{2}-[A-Za-z]{3}-\d{2}\.xlsx?$", re.I)),
    Amc("mf_helios", "MFHELIOS", "Helios Mutual Fund", "Helios", "https://www.heliosmf.in/portfolio-disclosure/",
        re.compile(r"helios-.*-fund-monthly-portfolio-as-on-.*\.xlsx?$", re.I), mode="per_scheme"),
    Amc("mf_baroda", "MFBARODA", "Baroda BNP Paribas Mutual Fund", "Baroda BNP Paribas",
        "https://www.barodabnpparibasmf.in/downloads/monthly-portfolio-scheme",
        re.compile(r"BOBBNPMF_Monthly_Portfolio_\d{2}-\d{2}-\d{4}_\d+\.xlsx?$", re.I)),
    Amc("mf_quantum", "MFQUANTUM", "Quantum Mutual Fund", "Quantum", "https://www.quantumamc.com/portfolio/combined/-1/1/0/0",
        re.compile(r"/FileCDN/FactSheet/[0-9a-f-]+\.xlsx$", re.I), text=re.compile(r"All Funds", re.I)),
    Amc("mf_groww", "MFGROWW", "Groww Mutual Fund", "Groww", "https://growwmf.in/statutory-disclosure/portfolio",
        re.compile(r"Monthly%20Portfolio-.*\.xlsx$", re.I)),
    Amc("mf_dsp", "MFDSP", "DSP Mutual Fund", "DSP", "https://www.dspim.com/about-us/mandatory-disclosure/portfolio-disclosures",
        re.compile(r"/monthend-portfolios?[-_][^/]*\.zip$", re.I), mode="zip"),
    Amc("mf_union", "MFUNION", "Union Mutual Fund", "Union", "https://www.unionmf.com/about-us/downloads/monthly-portfolio",
        re.compile(r"/monthly-portfolio-report-union-[^/?]*\.xlsx?(\?[^/]*)?$", re.I), mode="per_scheme"),
]
ADAPTERS += [
    Amc("mf_sbi", "MFSBI", "SBI Mutual Fund", "SBI", "https://www.sbimf.com/portfolios",
        re.compile(r"/scheme-portfolios/all-schemes?-monthly-portfolio---as-on-[^/?]*\.xlsx$", re.I), lister="sbi",
        notes="list from the page's own JSON call; robots.txt disallows URLs with a query, so links are used without it"),
    Amc("mf_uti", "MFUTI", "UTI Mutual Fund", "UTI", "https://www.utimf.com/downloads/consolidate-all-portfolio-disclosure",
        re.compile(r"uti_mf_scheme_portfolios_[^/]*\.zip", re.I), mode="zip", lister="uti",
        notes="list from /api/get-consolidate-portfolio-disclosure?year=&month= (one zip of all schemes per month)"),
]
BY_KEY = {a.key: a for a in ADAPTERS}
BY_AMFI = {a.amfi_name.casefold(): a for a in ADAPTERS}

GENERIC_BRAND = {"india", "mf"}
SPLIT_WORDS = {"smallcap": "small cap", "midcap": "mid cap", "flexicap": "flexi cap", "multicap": "multi cap", "largecap": "large cap"}


def family_of(name: str, amc_name: str) -> str:
    """Scheme name without the AMC brand: 'Axis Focused Fund' -> 'Focused Fund'; 'BANDHAN MULTI ...' -> 'Multi ...'."""
    brand = {w.casefold() for w in re.sub(r"\bmutual fund\b", "", amc_name, flags=re.I).split()} | GENERIC_BRAND
    words = name.split()
    while len(words) > 2 and words[0].casefold() in brand:
        words = words[1:]
    out = " ".join(words)
    return out.title() if out.isupper() else out


def name_pattern(name: str) -> re.Pattern:
    """One rule for links and sheet titles: words in order, any separators, 'midcap' = 'mid cap', '&' = 'and' (optional)."""
    n = name.casefold().replace("&", " and ")
    for k, v in SPLIT_WORDS.items():
        n = re.sub(rf"\b{k}\b", v, n)
    words = [w for w in re.split(r"[^a-z0-9]+", n) if w]
    sep = r"[\W_]*"
    body = ""
    for i, w in enumerate(words):
        if w == "and":
            body += rf"(?:(?:and|&){sep})?"
        else:
            body += re.escape(w) + (sep if i < len(words) - 1 else "")
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])", re.I)


def month_from(text: str) -> date | None:
    t = re.sub(r"(?<=\d)\.(?=\d)", " ", unquote(text)).replace("_", " ").replace("-", " ")  # 31.10.2026 -> 31 10 2026
    mon = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
    for pat, gm, gy in ((rf"\b{mon}\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s+(\d{{4}})\b", 1, 2),  # january 31 2026
                        (rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{mon}\s*,?\s+(\d{{4}})\b", 1, 2)):  # 31st october 2026
        m = re.search(pat, t, re.I)
        if m:
            return date(int(m.group(gy)), MONTHS[m.group(gm).lower()[:3]], 1)
    m = re.search(r"\b(\d{2})\s(\d{2})\s(\d{4})\b", t)  # Baroda: 31-10-2026
    if m and 1 <= int(m.group(2)) <= 12:
        return date(int(m.group(3)), int(m.group(2)), 1)
    m = re.search(r"\b(\d{2})\s([a-z]{3})\s(\d{2})\b", t, re.I)  # Nippon: 31-Oct-26
    if m and m.group(2).lower() in MONTHS:
        return date(2000 + int(m.group(3)), MONTHS[m.group(2).lower()], 1)
    return parse_month(t)


def _list_sbi(client: PoliteClient, months: int) -> list[tuple[str, str]]:
    """SBI's page fills its table from this call (Content/Service/Portfolios.js: BindPortfolioSheets)."""
    resp = client.post("https://www.sbimf.com/ajaxcall/CMS/GetSchemePortfolioSheets",
                       json={"FundId": 0, "PSYear": "", "PSMonth": "", "PSFrequency": "Monthly"},
                       headers={"Content-Type": "application/json;charset=utf-8"})
    resp.raise_for_status()
    out = []
    for el in LexborHTMLParser(resp.text).css("a[href]"):
        href = (el.attributes.get("href") or "").split("?")[0]  # robots.txt: Disallow /*?*
        out.append((href, re.sub(r"\s+", " ", el.text(strip=True))))
    return out


def _list_uti(client: PoliteClient, months: int) -> list[tuple[str, str]]:
    """UTI's page asks /api/get-consolidate-portfolio-disclosure for one month at a time."""
    out = []
    today = date.today()
    y, m = today.year, today.month
    for _ in range(months + 2):  # the current month is usually not out yet
        name = date(y, m, 1).strftime("%B")
        resp = client.get(f"https://www.utimf.com/api/get-consolidate-portfolio-disclosure?year={y}&month={name}")
        if resp.status_code == 200:
            for row in resp.json().get("rows", []):
                url = row.get("url") or row.get("doc")
                if url:
                    out.append((url, f"{row.get('name', '')} {name} {y}"))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


LISTERS = {"sbi": _list_sbi, "uti": _list_uti}


def discover(client: PoliteClient, a: Amc, months: int, schemes: list[SchemeRef] | None = None) -> dict[str | None, list[FileRef]]:
    """{scheme name (per_scheme) or None (one file for all): newest-first file refs, at most `months` each}."""
    hits: list[tuple[str, str]] = []
    if a.lister:
        hits = [(u, txt) for u, txt in LISTERS[a.lister](client, months) if a.link.search(u)]
        resp = None
    else:
        resp = client.get(a.page)
        resp.raise_for_status()
        for el in LexborHTMLParser(resp.text).css("a[href]"):
            href = el.attributes.get("href") or ""
            if a.link.search(href):
                hits.append((urljoin(str(resp.url), href), re.sub(r"\s+", " ", el.text(strip=True))))
    if not hits and resp is not None:  # some pages carry the links in embedded JSON / scripts rather than <a> tags
        for u in set(re.findall(r"""https?://[^"'\s<>\\]+|/[^"'\s<>\\]+\.(?:xlsx?|zip)""", resp.text)):
            if a.link.search(u):
                hits.append((urljoin(str(resp.url), u), ""))
    groups: dict[str | None, dict] = {}
    for url, text in hits:
        if a.text and not a.text.search(text):
            continue
        owner = None
        if a.mode == "per_scheme":
            owner = next((s.name for s in (schemes or []) if s.pattern.search(unquote(url).split("?")[0].rsplit("/", 1)[-1])), None)
            if owner is None:
                continue
        mo = month_from(f"{text} {unquote(url).split('?')[0].rsplit('/', 1)[-1]}")
        groups.setdefault(owner, {}).setdefault(mo or url, FileRef(a.key, url, text, mo))
    out = {}
    for owner, seen in groups.items():
        dated = sorted((r for r in seen.values() if r.month), key=lambda r: r.month, reverse=True)
        undated = [r for r in seen.values() if not r.month]
        out[owner] = (dated + undated)[:months]
    return out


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
