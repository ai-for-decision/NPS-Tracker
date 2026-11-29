"""Read a video transcript into timed segments.

Accepted formats (detected from the content, not the file name):
  - YouTube's transcript panel, copied as text: a timestamp line ("1:05" or "1:05 1 minute, 5 seconds"),
    then the words on the following line(s).
  - SRT and WebVTT subtitle files (YouTube Studio > Subtitles > Download).
  - Whisper JSON ({"segments": [{"start": 1.2, "text": "..."}]}).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Segment:
    start: float  # seconds from the start of the video
    text: str


def fmt_time(seconds: float) -> str:
    """YouTube chapter style: m:ss, or h:mm:ss past an hour."""
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def parse_time(text: str) -> float:
    """'1:05' / '01:02:03' / '00:01:05,500' / '00:01:05.500' -> seconds."""
    text = text.strip().replace(",", ".")
    parts = text.split(":")
    if not 2 <= len(parts) <= 3:
        raise ValueError(f"not a timestamp: {text!r}")
    total = 0.0
    for p in parts:
        total = total * 60 + float(p)
    return total


_PANEL_TS = re.compile(r"^(\d{1,2}(?::\d{2}){1,2})(?:\s+(.*))?$")
# The spoken-out duration YouTube puts after each timestamp ("1 minute, 5 seconds"), which is not transcript text.
_DURATION_WORDS = re.compile(r"^\s*(?:\d+\s+hours?,?\s*)?(?:\d+\s+minutes?,?\s*)?(?:\d+\s+seconds?)?\s*$")
_CUE = re.compile(r"^(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3})\s*-->\s*\S+")


def parse(text: str) -> list[Segment]:
    stripped = text.lstrip("﻿").strip()
    if stripped.startswith("{"):
        return _parse_whisper(json.loads(stripped))
    if "-->" in stripped:
        return _parse_cues(stripped)
    return _parse_panel(stripped)


def load(path: str | Path) -> list[Segment]:
    segs = parse(Path(path).read_text(encoding="utf-8"))
    if not segs:
        raise ValueError(f"no timed lines found in {path}")
    return segs


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()


def _parse_whisper(data: dict) -> list[Segment]:
    return [Segment(float(s["start"]), _clean(s["text"])) for s in data.get("segments", []) if _clean(s.get("text", ""))]


def _parse_cues(text: str) -> list[Segment]:
    out: list[Segment] = []
    start: float | None = None
    words: list[str] = []
    for line in text.splitlines():
        m = _CUE.match(line.strip())
        if m:
            if start is not None and words:
                out.append(Segment(start, _clean(" ".join(words))))
            start, words = parse_time(m.group(1)), []
        elif start is not None and line.strip() and not line.strip().isdigit():
            words.append(line)
        elif not line.strip() and start is not None and words:
            out.append(Segment(start, _clean(" ".join(words))))
            start, words = None, []
    if start is not None and words:
        out.append(Segment(start, _clean(" ".join(words))))
    # Auto-captions repeat the previous line in rolling cues; drop exact repeats.
    dedup: list[Segment] = []
    for s in out:
        if not dedup or s.text != dedup[-1].text:
            dedup.append(s)
    return dedup


def _parse_panel(text: str) -> list[Segment]:
    out: list[Segment] = []
    start: float | None = None
    words: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = _PANEL_TS.match(line)
        if m:
            if start is not None and words:
                out.append(Segment(start, _clean(" ".join(words))))
            start, words = parse_time(m.group(1)), []
            rest = m.group(2) or ""
            if rest and not _DURATION_WORDS.match(rest):
                words.append(rest)
        elif start is not None:
            words.append(line)
    if start is not None and words:
        out.append(Segment(start, _clean(" ".join(words))))
    return out


def as_timed_text(segs: list[Segment]) -> str:
    """One line per segment: '[m:ss] words'. This is what the AI step reads."""
    return "\n".join(f"[{fmt_time(s.start)}] {s.text}" for s in segs)
