"""NPS Trust published scheme returns and inception dates ("Returns under NPS" page).

weekly-graphs-details?graphchan=<category id>&wyear=<1|3|5|7|10|inception> returns
'[{"name":"SBI","y":1.01}, ...]###<html>'. For wyear=inception the html part has a table row
'Inception Date | <date per PF, same order as the JSON list without Benchmark>'.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import urlencode

from selectolax.lexbor import LexborHTMLParser

from nps.http import PoliteClient
from nps.sources import npst

YEARS = {"1": "1Y", "3": "3Y", "5": "5Y", "7": "7Y", "10": "10Y", "inception": "SI"}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


class LayoutChanged(ValueError):
    pass


@dataclass
class Item:
    pf_label: str
    value: Decimal | None
    inception: date | None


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


def url(category_id: str, wyear: str) -> str:
    return npst.BASE + "weekly-graphs-details?" + urlencode({"graphchan": category_id, "wyear": wyear})


def parse(text: str, wyear: str) -> list[Item]:
    body, _, html = text.partition("###")
    body = body.strip()
    if not body or body in ("[]", "Invalid Data"):
        return []
    if not body.startswith("["):
        raise LayoutChanged(f"unexpected body start {body[:40]!r}")
    data = [x for x in json.loads(body) if str(x.get("name", "")).lower() != "benchmark"]
    dates: list[date | None] = [None] * len(data)
    if wyear == "inception":
        found = re.findall(r"<td>\s*(\d{1,2} \w{3} \d{4})\s*</td>", html)
        if len(found) != len(data):
            raise LayoutChanged(f"{len(found)} inception dates for {len(data)} PFs")
        dates = [datetime.strptime(d, "%d %b %Y").date() for d in found]
    return [Item(str(x["name"]), None if x.get("y") is None else Decimal(str(x["y"])), d) for x, d in zip(data, dates)]


def pf_matches(chart_name: str, pf_short: str, pf_name: str) -> bool:
    c = chart_name.upper()
    return c in (pf_short or "").upper().split() or c in (pf_name or "").upper().replace(".", " ").split()
