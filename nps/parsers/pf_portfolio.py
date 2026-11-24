"""Per-PF portfolio parsers. Each PF has a fingerprint (how its files look) and a sheet chooser.

parse(pf, content) -> {scheme_family: ParsedSheet} for every sheet we recognise.
Unknown layouts raise LayoutUnknown so the file is quarantined, never guessed.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Callable

from python_calamine import CalamineWorkbook

from nps.parsers.pf_sheet import LayoutUnknown, ParsedSheet, read

PARSER_VERSION = "pf_portfolio/1"

FAMILY_RE = re.compile(r"SCHEME\s*[-:]?\s*([ECG])\s*[-]?\s*TIER\s*[-]?\s*(II|I|2|1)\b", re.I)


def family_from_label(label: str | None) -> str | None:
    """'NPS TRUST A/C LIC PENSION FUND SCHEME E - TIER I' -> 'SCHEME E - TIER I'."""
    if not label:
        return None
    m = FAMILY_RE.search(label)
    if not m:
        return None
    tier = {"1": "I", "2": "II"}.get(m.group(2), m.group(2).upper())
    return f"SCHEME {m.group(1).upper()} - TIER {tier}"


@dataclass(frozen=True)
class PfLayout:
    pf: str
    fingerprint: Callable[[list[str]], bool]  # on sheet names
    sheets: Callable[[list[str]], list[str]]  # which sheets hold scheme portfolios
    as_of_label: re.Pattern
    scheme_label: re.Pattern
    fund_label: re.Pattern
    fund_must_match: re.Pattern


LAYOUTS = {
    "lic": PfLayout(
        pf="lic",
        fingerprint=lambda names: len(names) >= 1,
        sheets=lambda names: names[:1],  # one scheme per file
        as_of_label=re.compile(r"portfolio statement as on", re.I),
        scheme_label=re.compile(r"^name of the scheme\s*:?", re.I),
        fund_label=re.compile(r"^name of the pension fund\s*:?", re.I),
        fund_must_match=re.compile(r"\bLIC PENSION FUND\b", re.I),
    ),
    "aditya_birla": PfLayout(
        pf="aditya_birla",
        fingerprint=lambda names: any(n.strip().upper().startswith("PORT_") for n in names),
        sheets=lambda names: [n for n in names if n.strip().upper().startswith("PORT_")],
        as_of_label=re.compile(r"^month$", re.I),
        scheme_label=re.compile(r"^scheme name$", re.I),
        fund_label=re.compile(r"^name of pension fund$", re.I),
        fund_must_match=re.compile(r"ADITYA BIRLA", re.I),
    ),
    **{pf: PfLayout(
        pf=pf,
        fingerprint=lambda names: any(n.strip().lower().startswith("scheme") for n in names),
        sheets=lambda names: [n for n in names if n.strip().lower().startswith("scheme")],
        as_of_label=re.compile(r"^portfolio statement as on", re.I),
        scheme_label=re.compile(r"^name of the scheme\s*:?", re.I),
        fund_label=re.compile(r"^name of the pension fund\s*:?", re.I),
        fund_must_match=re.compile(pat, re.I),
    ) for pf, pat in (("icici", r"\bICICI\b"), ("dsp", r"\bDSP\b"), ("axis", r"\bAXIS\b"))},
    # Files that reach us through the inbox folder (sites block automated access). Same PFRDA labels;
    # every sheet is tried and family_from_label keeps the schemes we know.
    **{pf: PfLayout(
        pf=pf,
        fingerprint=lambda names: len(names) >= 1,
        sheets=lambda names: list(names),
        as_of_label=re.compile(r"portfolio statement as on", re.I),
        scheme_label=re.compile(r"^name of the scheme\s*:?", re.I),
        fund_label=re.compile(r"^name of the pension fund\s*:?", re.I),
        fund_must_match=re.compile(pat, re.I),
    ) for pf, pat in (("kotak", r"\bKOTAK\b"), ("sbi", r"\bSBI\b"), ("uti", r"\bUTI\b"),
                      ("hdfc", r"\bHDFC\b"), ("tata", r"\bTATA\b"))},
}

# Which PF a workbook belongs to, from its "Name of the Pension Fund" label (order matters: most specific first).
FUND_PATTERNS = [(pf, LAYOUTS[pf].fund_must_match) for pf in
                 ("aditya_birla", "icici", "dsp", "axis", "kotak", "sbi", "uti", "hdfc", "tata", "lic")]


def parse(pf: str, content: bytes, only_family: str | None = None) -> dict[str, ParsedSheet]:
    layout = LAYOUTS.get(pf)
    if layout is None:
        raise LayoutUnknown(f"no parser for PF {pf!r}")
    try:
        wb = CalamineWorkbook.from_filelike(io.BytesIO(content))
    except Exception as e:
        raise LayoutUnknown(f"not a readable workbook: {type(e).__name__}: {e}") from None
    names = wb.sheet_names
    if not layout.fingerprint(names):
        raise LayoutUnknown(f"{pf}: sheet names {names[:8]} don't match the known layout")
    out: dict[str, ParsedSheet] = {}
    errors: list[str] = []
    for name in layout.sheets(names):
        rows = wb.get_sheet_by_name(name).to_python()
        try:
            ps = read(name, rows, layout.as_of_label, layout.scheme_label, layout.fund_label)
        except LayoutUnknown as e:
            errors.append(str(e))
            continue
        if not ps.fund_label or not layout.fund_must_match.search(ps.fund_label):
            raise LayoutUnknown(f"{pf}/{name}: fund label {ps.fund_label!r} is not {layout.fund_must_match.pattern}")
        fam = family_from_label(ps.scheme_label)
        if fam is None:
            continue  # a sheet for a scheme outside E/C/G Tier I/II (e.g. Tax Saver, MSF) - not handled yet
        if only_family and fam != only_family:
            continue
        if fam in out:
            raise LayoutUnknown(f"{pf}: two sheets claim {fam} ({out[fam].sheet}, {name})")
        out[fam] = ps
    if only_family and only_family not in out:
        raise LayoutUnknown(f"{pf}: no sheet for {only_family}; sheet errors: {errors}")
    return out
