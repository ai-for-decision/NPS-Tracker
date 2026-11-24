"""One sector per stock, named after the Nifty sector index that covers it. One definition.

Rule, in order (the basis is always shown next to the sector):
1. "index"    - the stock is a constituent of a Nifty sector index, per the newest month-end holdings of an
                ETF / index fund tracking that index (table index_member). Nifty PSU Bank and Nifty Private Bank
                roll up into Nifty Bank. If a stock is in several, the first in INDEX_PRIORITY wins
                (Financial Services last: it overlaps banks).
2. "industry" - otherwise SEBI's uniform industry from MF disclosures (table security_industry) is mapped
                with INDUSTRY_SECTOR below: e.g. Diversified FMCG -> Nifty FMCG, Finance -> Nifty Financial Services.
                Industries that no Nifty sector index covers keep a plain sector name (Capital Goods, Telecom, ...).
3. none       - "Sector not known": no MF has disclosed the stock yet. Never guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import sqlalchemy as sa

NIFTY_SECTORS = [
    "Nifty Bank", "Nifty Financial Services", "Nifty IT", "Nifty FMCG", "Nifty Auto", "Nifty Pharma", "Nifty Healthcare",
    "Nifty Metal", "Nifty Oil & Gas", "Nifty Energy", "Nifty Realty", "Nifty Consumer Durables", "Nifty Media",
    "Nifty Chemicals",
]
OTHER_SECTORS = ["Capital Goods", "Construction & Materials", "Telecom", "Consumer Services & Retail", "Textiles",
                 "Transport & Services", "Diversified & Others"]
UNKNOWN = "Sector not known"
SECTOR_ORDER = NIFTY_SECTORS + OTHER_SECTORS + [UNKNOWN]

INDEX_SECTOR = {"Nifty PSU Bank": "Nifty Bank", "Nifty Private Bank": "Nifty Bank"}  # others map to themselves
INDEX_PRIORITY = ["Nifty Bank", "Nifty PSU Bank", "Nifty Private Bank", "Nifty IT", "Nifty Pharma", "Nifty Auto", "Nifty FMCG",
                  "Nifty Metal", "Nifty Oil & Gas", "Nifty Energy", "Nifty Realty", "Nifty Consumer Durables", "Nifty Media",
                  "Nifty Chemicals", "Nifty Healthcare", "Nifty Financial Services"]

# SEBI / AMFI uniform industry (as written in MF disclosures, case-blind) -> sector.
INDUSTRY_SECTOR = {k.casefold(): v for v, ks in {
    "Nifty Bank": ["Banks"],
    "Nifty Financial Services": ["Finance", "Capital Markets", "Insurance", "Financial Technology (Fintech)"],
    "Nifty IT": ["IT - Software", "IT - Services", "IT - Hardware"],
    "Nifty FMCG": ["Diversified FMCG", "Personal Products", "Food Products", "Beverages", "Cigarettes & Tobacco Products",
                   "Household Products", "Agricultural Food & other Products"],
    "Nifty Auto": ["Automobiles", "Auto Components", "Agricultural, Commercial & Construction Vehicles"],
    "Nifty Pharma": ["Pharmaceuticals & Biotechnology"],
    "Nifty Healthcare": ["Healthcare Services", "Healthcare Equipment & Supplies"],
    "Nifty Metal": ["Ferrous Metals", "Non - Ferrous Metals", "Diversified Metals", "Minerals & Mining", "Metals & Minerals Trading"],
    "Nifty Oil & Gas": ["Petroleum Products", "Oil", "Gas"],
    "Nifty Energy": ["Power", "Consumable Fuels"],
    "Nifty Realty": ["Realty"],
    "Nifty Consumer Durables": ["Consumer Durables"],
    "Nifty Media": ["Entertainment", "Media", "Printing & Publication"],
    "Nifty Chemicals": ["Chemicals & Petrochemicals", "Fertilizers & Agrochemicals"],
    "Capital Goods": ["Electrical Equipment", "Industrial Products", "Industrial Manufacturing", "Aerospace & Defense",
                      "Electrodes & Refractories", "Engineering Services"],
    "Construction & Materials": ["Construction", "Cement & Cement Products", "Other Construction Materials"],
    "Telecom": ["Telecom - Services", "Telecom - Equipment & Accessories"],
    "Consumer Services & Retail": ["Retailing", "Leisure Services", "Other Consumer Services"],
    "Textiles": ["Textiles & Apparels"],
    "Transport & Services": ["Transport Services", "Transport Infrastructure", "Transportation", "Commercial Services & Supplies"],
    "Diversified & Others": ["Diversified", "Miscellaneous", "Paper, Forest & Jute Products", "Other Utilities"],
}.items() for k in ks}


@dataclass(frozen=True)
class SectorOf:
    sector: str
    basis: str | None  # "index" | "industry" | None
    index: str | None = None  # e.g. "Nifty Private Bank" (the index the stock is in)
    index_as_of: date | None = None
    industry: str | None = None  # SEBI industry, when known

    def as_dict(self) -> dict:
        return {"sector": self.sector, "sector_basis": self.basis, "sector_index": self.index,
                "sector_index_as_of": self.index_as_of.isoformat() if self.index_as_of else None, "sebi_industry": self.industry}


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x))


class SectorBook:
    """Reference data loaded once per request."""

    def __init__(self, conn, t) -> None:
        im = t.index_member
        newest = {x.index_name: _d(x.d) for x in conn.execute(sa.select(im.c.index_name, sa.func.max(im.c.as_of).label("d"))
                                                              .group_by(im.c.index_name))}
        self.index_as_of = newest
        self.members: dict[str, list[str]] = {}
        for x in conn.execute(sa.select(im.c.index_name, im.c.as_of, im.c.isin)):
            if _d(x.as_of) == newest[x.index_name]:
                self.members.setdefault(x.isin, []).append(x.index_name)
        self.industry = {x.isin: x.industry for x in conn.execute(sa.select(t.security_industry.c.isin, t.security_industry.c.industry))}

    def of(self, isin: str | None) -> SectorOf:
        return classify(isin, self.members.get(isin or "", []), self.industry.get(isin or ""), self.index_as_of)


def classify(isin: str | None, indices: list[str], industry: str | None, index_as_of: dict[str, date] | None = None) -> SectorOf:
    if indices:
        idx = min(indices, key=lambda i: INDEX_PRIORITY.index(i) if i in INDEX_PRIORITY else 99)
        return SectorOf(INDEX_SECTOR.get(idx, idx), "index", idx, (index_as_of or {}).get(idx), industry)
    if industry and industry.casefold() in INDUSTRY_SECTOR:
        return SectorOf(INDUSTRY_SECTOR[industry.casefold()], "industry", None, None, industry)
    return SectorOf(UNKNOWN, None, None, None, industry)
