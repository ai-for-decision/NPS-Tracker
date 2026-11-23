"""Scheme / variant classification from NPS Trust's own short labels.

A scheme is one portfolio (e.g. SBI 'SCHEME E - TIER I'); a variant is one NAV series of it
(POP, GS, DIRECT). Only labels matching a known pattern are classified; everything else is
kept with plan 'NA' and classified=False so it shows up in reports instead of being guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PLAN_RE = re.compile(r"^(?P<family>.+?)\s*-?\s*\b(?P<plan>POP|GS|DIRECT)$", re.I)
ASSET_TIER_RE = re.compile(r"\bSCHEME\s+(?P<ac>[ECGA])\s*-\s*TIER\s+(?P<tier>II|I)\b", re.I)


@dataclass(frozen=True)
class Classified:
    family: str
    plan: str
    asset_class: str | None
    tier: str | None
    classified: bool


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def classify(short_label: str | None, published_name: str) -> Classified:
    if not short_label:
        return Classified(_norm(published_name), "NA", None, None, False)
    label = _norm(short_label)
    m = PLAN_RE.match(label)
    family, plan = (_norm(m.group("family")).rstrip(" -"), m.group("plan").upper()) if m else (label, "NA")
    at = ASSET_TIER_RE.search(family)
    return Classified(family, plan, at.group("ac").upper() if at else None, at.group("tier").upper() if at else None, True)


def category(short_label: str | None, published_name: str) -> str:
    """Peer group for ranks: the same NPS Trust label across PFs, e.g. 'SCHEME E - TIER I POP'."""
    return _norm(short_label) if short_label else _norm(published_name)
