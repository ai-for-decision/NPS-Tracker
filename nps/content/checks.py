"""Checks on the AI step's output, done by code: chapters YouTube will accept, and numbers we can trace."""

from __future__ import annotations

import re

from nps.content.transcript import fmt_time, parse_time

MIN_CHAPTER_GAP_S = 10  # YouTube's own minimum chapter length


def fix_chapters(chapters: list[dict], duration_s: float) -> tuple[list[tuple[float, str]], list[str]]:
    """Make the chapter list valid for YouTube: first at 0:00, increasing, >= 10 s apart, inside the video,
    at least 3 of them. Returns the fixed list and notes on anything changed."""
    notes, rows = [], []
    for ch in chapters:
        try:
            rows.append((parse_time(ch["start"]), ch["title"].strip()))
        except (ValueError, KeyError):
            notes.append(f"dropped a chapter with an unreadable time: {ch!r}")
    rows.sort()
    out: list[tuple[float, str]] = []
    for t, title in rows:
        if t > duration_s + 5:
            notes.append(f"dropped '{title}' at {fmt_time(t)}: after the end of the video")
        elif out and t - out[-1][0] < MIN_CHAPTER_GAP_S:
            notes.append(f"dropped '{title}' at {fmt_time(t)}: under {MIN_CHAPTER_GAP_S}s after the previous chapter")
        else:
            out.append((t, title))
    if out and out[0][0] != 0:
        if out[0][0] < MIN_CHAPTER_GAP_S:
            notes.append(f"moved the first chapter from {fmt_time(out[0][0])} to 0:00")
            out[0] = (0.0, out[0][1])
        else:
            notes.append("added an 'Introduction' chapter at 0:00 (YouTube requires one)")
            out.insert(0, (0.0, "Introduction"))
    if len(out) < 3:
        notes.append(f"only {len(out)} chapters: YouTube shows chapters only when there are at least 3")
    return out, notes


_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\s*(%|percent|cr\b|crore|lakh)?", re.I)


def _norm(n: str) -> str:
    n = n.replace(",", "")
    return n.rstrip("0").rstrip(".") if "." in n else n


def known_numbers(*texts: str) -> set[str]:
    return {_norm(m.group(1)) for t in texts for m in _NUM.finditer(t)}


def untraced_numbers(text: str, known: set[str]) -> list[str]:
    """Numbers with a unit (%, crore, lakh) or a decimal point that appear in neither the fact sheet nor the
    transcript. Plain small integers (counts, years, '5 funds') are not checked."""
    bad = []
    for m in _NUM.finditer(text):
        raw, unit = m.group(1), m.group(2)
        if not unit and "." not in raw:
            continue
        if _norm(raw) not in known:
            bad.append(m.group(0).strip())
    return sorted(set(bad))
