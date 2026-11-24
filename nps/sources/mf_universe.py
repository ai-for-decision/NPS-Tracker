"""The mutual-fund universe: sources/mf_universe.yaml (categories x AMCs) resolved against AMFI NAVAll.txt.

One scheme = one fund, tracked through its Direct Plan - Growth option (the AMFI code we store NAVs for).
Nothing is typed in by hand: names and codes come from AMFI on each run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from nps import config

CONFIG = config.ROOT / "sources" / "mf_universe.yaml"
HEADER = re.compile(r"^Open Ended Schemes\s*\(\s*(Equity|Hybrid|Debt|Other|Solution Oriented)\s+Schemes?\s*-\s*(.+?)\s*\)\s*$", re.I)
DIRECT_GROWTH = re.compile(r"\bdirect\b.*\bgrowth\b|\bgrowth\b.*\bdirect\b", re.I)
NOT_GROWTH = re.compile(r"idcw|dividend|bonus|payout|reinvest|segregated", re.I)
SUFFIX = re.compile(r"\s*[-–(]\s*(direct|regular|growth|plan|option).*$", re.I)


@dataclass(frozen=True)
class MFScheme:
    amc: str  # AMFI's AMC name
    category: str  # short tag, e.g. "Flexi"
    amfi_category: str
    name: str  # scheme name without plan / option, e.g. "Axis Focused Fund"
    amfi_code: str  # Direct Plan - Growth
    amfi_name: str  # full AMFI line name


def load_config(path: Path = CONFIG) -> dict:
    return yaml.safe_load(path.read_text())


def base_name(amfi_name: str) -> str:
    """'UTI - Flexi Cap Fund.' -> 'UTI Flexi Cap Fund'; 'UTI Focused Fund (30 stocks)' -> 'UTI Focused Fund'."""
    n = re.sub(r"\s+", " ", amfi_name).strip()
    n = SUFFIX.sub("", n).strip(" -")
    n = re.sub(r"\s*\([^)]*\)\s*$", "", n)  # trailing note in brackets
    n = re.sub(r"^(\S+)\s+-\s+", r"\1 ", n)  # 'UTI - X' -> 'UTI X'
    return n.rstrip(" .")


def resolve(navall_text: str, cfg: dict) -> tuple[list[MFScheme], list[str]]:
    """Schemes in the chosen categories and AMCs, one Direct-Growth code each. Returns (schemes, notes)."""
    cats = cfg["categories"]
    amcs = {a.casefold(): a for a in cfg["amcs"]}
    pats = [(tag, c, re.compile(c["amfi"], re.I)) for tag, c in cats.items()]
    found: dict[tuple[str, str], MFScheme] = {}
    notes: list[str] = []
    cat_now = amc_now = None
    for line in navall_text.splitlines():
        s = line.strip()
        if not s:
            continue
        h = HEADER.match(s)
        if h:
            cat_now = h.group(2).strip()
            amc_now = None
            continue
        if ";" not in s:
            if not s.lower().startswith("open ended") and not s.lower().startswith("close ended") and not s.lower().startswith("interval"):
                amc_now = s
            else:
                cat_now = None  # close ended / interval: not followed
            continue
        f = s.split(";")
        if len(f) != 8 or not f[0].isdigit() or cat_now is None or amc_now is None:
            continue
        if amc_now.casefold() not in amcs:
            continue
        for tag, c, _ in [x for x in pats if x[2].search(cat_now)]:
            name = f[3].strip()
            if c.get("name") and not re.search(c["name"], name, re.I):
                continue
            if c.get("exclude") and re.search(c["exclude"], name, re.I):
                continue
            plan, option = f[4].strip(), f[5].strip()  # 8 fields: code;isin;isin2;name;plan;option;nav;date
            full = f"{name} {plan} {option}"
            if not DIRECT_GROWTH.search(full) or NOT_GROWTH.search(full):
                continue
            b = base_name(name)
            k = (amcs[amc_now.casefold()], b.casefold())
            if k in found:
                if found[k].amfi_code != f[0]:
                    notes.append(f"{b}: more than one Direct-Growth code ({found[k].amfi_code}, {f[0]}); kept the first")
                continue
            found[k] = MFScheme(amcs[amc_now.casefold()], tag, cat_now, b, f[0], f"{name} - {plan} - {option}")
    present = {k[0] for k in found}
    for a in cfg["amcs"]:
        if a not in present:
            notes.append(f"{a}: no scheme in the chosen categories (or AMC name differs in AMFI)")
    return sorted(found.values(), key=lambda m: (m.amc, m.category, m.name)), notes
