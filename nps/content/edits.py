"""Your edits to one session's post cards: words, which cards and in what order, display names, which funds are shown.
Saved as content/edits/<session id>.json (next to nothing else, so regenerating never overwrites them), and applied
by `nps annotate posts`, the website and the 9am routine alike.

What can be edited:   title, subtitle and "swipe" line of the first card; the closing card's text; which cards appear
                      and their order (up to 18); a tidier display name for a fund or holding; for a holding, which
                      fund is the headline and which other funds are listed.
What can NOT be:      every number (% of fund, ₹ bought/sold, change in units, assets), the status, which fund holds
                      what, the source line and the disclaimer. They come only from the disclosures.

Checks on save: a display name must be a recognisable form of the disclosed name (shares a word with it or with one
of its spoken names), and any number typed into a text must already be one of the card numbers.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from nps import config
from nps.content import checks

MAX_CARDS = 18
EDITS_DIR = config.ROOT / "content" / "edits"


class CardEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")  # nothing else can be sent: no field for any number exists
    name: str | None = Field(default=None, max_length=80)        # display name
    fund: str | None = Field(default=None, max_length=120)       # holding: scheme key of the headline fund
    others: list[str] | None = Field(default=None, max_length=3)  # holding: scheme keys of the other funds listed


class Edits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: int = 1
    title: str | None = Field(default=None, max_length=80)
    subtitle: str | None = Field(default=None, max_length=140)
    cta: str | None = Field(default=None, max_length=24)
    closing_text: str | None = Field(default=None, max_length=240)
    slides: list[str] | None = Field(default=None, max_length=MAX_CARDS)  # card keys in order; None = automatic choice
    cards: dict[str, CardEdit] = Field(default_factory=dict)

    def is_empty(self) -> bool:
        return not (self.title or self.subtitle or self.cta is not None or self.closing_text or self.slides is not None
                    or any(c.name or c.fund or c.others is not None for c in self.cards.values()))


class EditsError(ValueError):
    """Edits that can't be saved; .problems lists each reason in plain words."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def edits_dir() -> Path:
    return EDITS_DIR


def path_for(session_id: str) -> Path:
    return edits_dir() / f"{session_id}.json"


def load(session_id: str) -> Edits:
    p = path_for(session_id)
    if not p.exists():
        return Edits()
    try:
        return Edits.model_validate_json(p.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError):
        return Edits()  # a broken file never stops cards being made; the website shows the automatic choice


def stamp(session_id: str) -> str:
    p = path_for(session_id)
    return str(p.stat().st_mtime_ns) if p.exists() else "-"


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9&]+", s.lower()) if len(w) >= 3 or w == "&"}


def validate(e: Edits, candidates: dict[str, dict], known_numbers_text: str) -> Edits:
    """Check edits against what the session's cards can show. Returns cleaned edits or raises EditsError."""
    problems: list[str] = []
    e = e.model_copy(deep=True)
    e.title, e.subtitle, e.closing_text = _clean(e.title), _clean(e.subtitle), _clean(e.closing_text)
    if e.cta is not None:
        e.cta = " ".join(e.cta.split())  # an empty call to action hides it
    known = checks.known_numbers(known_numbers_text)
    for label, text in (("Title", e.title), ("Subtitle", e.subtitle), ("Swipe line", e.cta), ("Closing text", e.closing_text)):
        bad = checks.untraced_numbers(text or "", known)
        if bad:
            problems.append(f"{label}: {', '.join(bad)} is not one of this post's card numbers. Numbers on cards come "
                            "only from the disclosures; remove it or use the exact card figure.")
    if e.slides is not None:
        unknown = [k for k in e.slides if k not in candidates]
        if unknown:
            problems.append(f"Cards: {len(unknown)} card(s) are not in this session any more ({', '.join(unknown[:3])}).")
        if len(set(e.slides)) != len(e.slides):
            problems.append("Cards: a card is listed twice.")
        if not e.slides:
            problems.append("Cards: keep at least one card between the title and the closing card.")
    for key, ce in list(e.cards.items()):
        c = candidates.get(key)
        if c is None:
            problems.append(f"'{key}': not a card of this session.")
            continue
        ce.name = _clean(ce.name)
        if ce.name:
            allowed = _words(c["entity"]) | {w for a in c.get("aliases", []) for w in _words(a)}
            if not (_words(ce.name) & allowed):
                problems.append(f"Name '{ce.name}': must be a recognisable form of the disclosed name "
                                f"'{c['entity']}' (share a word with it), so the numbers stay with the right company.")
            bad = checks.untraced_numbers(ce.name, known)
            if bad:
                problems.append(f"Name '{ce.name}': numbers are not allowed in names ({', '.join(bad)}).")
        funds = {r["scheme_key"] for r in c.get("rows", [])}
        if ce.fund is not None and c["kind"] == "holding" and ce.fund not in funds:
            problems.append(f"{c['entity']}: the headline fund must be one that held it this month or last.")
        if ce.others is not None:
            if c["kind"] != "holding":
                problems.append(f"{c['entity']}: other funds can be chosen only on a holding's card.")
            elif any(k not in funds for k in ce.others) or len(set(ce.others)) != len(ce.others):
                problems.append(f"{c['entity']}: other funds must be different funds that held it this month or last.")
        if not (ce.name or ce.fund or ce.others is not None):
            del e.cards[key]
    if problems:
        raise EditsError(problems)
    return e


def save(session_id: str, e: Edits) -> Path:
    p = path_for(session_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    if e.is_empty():
        p.unlink(missing_ok=True)
        return p
    data = e.model_dump(mode="json", exclude_none=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p
