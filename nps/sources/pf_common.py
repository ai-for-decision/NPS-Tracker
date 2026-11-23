"""Shared pieces for pension-fund portfolio adapters."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


@dataclass(frozen=True)
class FileRef:
    pf: str
    url: str
    title: str
    month: date | None  # first day of the portfolio month, when the listing says it; else read from the file


def parse_month(text: str) -> date | None:
    """'October 2026', 'Sept_2026', 'Oct-26' -> date(2026, 10, 1). None if not found."""
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s_\-:,]*(\d{4}|\d{2})\b", text, re.I)
    if not m:
        return None
    y = int(m.group(2))
    y = y + 2000 if y < 100 else y
    return date(y, MONTHS[m.group(1).lower()[:3]], 1)
