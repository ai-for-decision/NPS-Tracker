"""Names the video talks about: fix caption mistakes, then find where each fund, stock and topic is mentioned.

Names come from the database (funds in scope, and what they held this month or last), plus
`content/glossary.yaml` for corrections, topics and spoken aliases. Matching is plain whole-word text
matching, no AI, so the "jump to" index is repeatable and every hit can be checked.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from nps import config
from nps.content.transcript import Segment

GLOSSARY_PATH = config.ROOT / "content" / "glossary.yaml"

# Words that are never used on their own as a short name for a company: too common in speech
# or shared by many companies.
_STOP_FIRST = {
    "india", "indian", "state", "bank", "national", "power", "gold", "silver", "nifty", "life", "global", "first",
    "new", "great", "united", "general", "central", "small", "home", "max", "star", "future", "capital", "steel",
    "energy", "industries", "trust", "fund", "growth", "direct", "export", "import", "punjab", "union", "eternal",
    "ultra", "hindustan", "bharat", "oil", "coal", "city", "mid", "large", "cash", "money", "metal", "motors", "multi",
}
_DICT = Path("/usr/share/dict/words")  # macOS / Linux word list; a first word that is an ordinary English word is not used alone


def _common_words() -> set[str]:
    try:
        return {w for w in _DICT.read_text(encoding="utf-8", errors="ignore").split() if w.islower()}
    except OSError:
        return set()
_SUFFIX = re.compile(
    r"\b(ltd|limited|inc|corp|corporation|co|plc|company|the|ag|sa|nv|holdings?|\(india\)|india)\b\.?", re.I)


@dataclass
class Entity:
    kind: str            # fund | stock | topic
    name: str            # display name
    aliases: set[str] = field(default_factory=set)  # lower-case phrases matched as whole words
    key: str | None = None   # scheme_key for funds; instrument ids for stocks are in ids
    ids: set[int] = field(default_factory=set)


@dataclass
class Glossary:
    corrections: dict[str, str]
    topics: dict[str, list[str]]
    aliases: dict[str, str]
    disclaimer: str

    @classmethod
    def load(cls, path: Path = GLOSSARY_PATH) -> "Glossary":
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        return cls(
            corrections={str(k): str(v) for k, v in (data.get("corrections") or {}).items()},
            topics={str(k): [str(x) for x in v] for k, v in (data.get("topics") or {}).items()},
            aliases={str(k): str(v) for k, v in (data.get("aliases") or {}).items()},
            disclaimer=" ".join(str(data.get("disclaimer") or "").split()),
        )


def _word_re(phrase: str) -> re.Pattern:
    return re.compile(r"(?<![\w&])" + re.escape(phrase).replace(r"\ ", r"\s+") + r"(?![\w&])", re.I)


def correct(segs: list[Segment], corrections: dict[str, str]) -> tuple[list[Segment], list[tuple[float, str, str]]]:
    """Apply caption corrections (longest phrase first). Returns new segments and a log of (time, before, after)."""
    rules = [(_word_re(k), v) for k, v in sorted(corrections.items(), key=lambda kv: -len(kv[0]))]
    out, log = [], []
    for s in segs:
        text = s.text
        for rx, repl in rules:
            def _sub(m, repl=repl):
                log.append((s.start, m.group(0), repl))
                return repl
            text = rx.sub(_sub, text)
        out.append(Segment(s.start, text))
    return out, log


def clean_name(name: str) -> str:
    """'RELIANCE INDUSTRIES LTD.' -> 'reliance industries'; drops legal suffixes and anything in brackets."""
    n = re.sub(r"\(.*?\)", " ", name)
    n = re.sub(r"[-–]\s*direct.*$", " ", n, flags=re.I)
    n = _SUFFIX.sub(" ", n)
    n = re.sub(r"[^\w&' ]+", " ", n)
    return re.sub(r"\s+", " ", n).strip().lower()


def build_entities(funds: list[dict], instruments: list[dict], glossary: Glossary) -> list[Entity]:
    """funds: [{scheme_key, display_name, short_name}]; instruments: [{instrument_id, name}] held in scope."""
    ents: list[Entity] = []
    for f in funds:
        short = (f.get("short_name") or "").strip()
        e = Entity("fund", f["display_name"], key=f["scheme_key"])
        e.aliases.add(clean_name(f["display_name"]))
        if short and len(short) >= 3:
            e.aliases.add(short.lower())
            first = short.split()[0].lower()
            if len(first) >= 4 and first not in _STOP_FIRST:
                e.aliases.add(first)
        ents.append(e)

    fund_words = {a for e in ents for a in e.aliases}
    topic_words = {w.lower() for ws in glossary.topics.values() for w in ws}
    by_clean: dict[str, Entity] = {}
    for ins in instruments:
        c = clean_name(ins["name"])
        if len(c) < 3 or c in topic_words:  # e.g. a holding named just "Silver": the topic covers it
            continue
        e = by_clean.get(c)
        if e is None:
            e = by_clean[c] = Entity("stock", ins["name"].strip())
            e.aliases.add(c)
        e.ids.add(ins["instrument_id"])
    # Single first word as a short name, only when it is distinctive and points to one company.
    firsts: dict[str, list[str]] = {}
    for c in by_clean:
        firsts.setdefault(c.split()[0], []).append(c)
    common = _common_words()
    for w, cs in firsts.items():
        if len(cs) == 1 and len(w) >= 4 and w not in _STOP_FIRST and w not in common and w not in fund_words and not w.isdigit():
            by_clean[cs[0]].aliases.add(w)

    for spoken, stored in glossary.aliases.items():
        target = stored.lower()
        for c, e in by_clean.items():
            if target in c or target in e.name.lower():
                e.aliases.add(spoken.lower())
        for e in ents:
            if target in e.name.lower():
                e.aliases.add(spoken.lower())
    ents.extend(by_clean.values())

    for topic, words in glossary.topics.items():
        ents.append(Entity("topic", topic, aliases={w.lower() for w in words}))
    return ents


@dataclass
class Mention:
    entity: Entity
    times: list[float]   # first time of each separate stretch of talk about it
    hits: int = 0        # caption lines that mention it


def match_spans(text: str, ents: list[Entity]) -> list[tuple[int, int, int]]:
    """Every (start, end, entity index) where an entity is named in `text`, after the longest-name rule:
    all matches first, then a name inside a longer name of another entity is dropped ("Bank of Baroda" (a stock)
    is not also a mention of the "Baroda" fund, and "Jio Financial Services" is not also "Jio Platforms").
    Topics never block names. Used by the video pipeline and by the live annotator, so both agree."""
    spans = []
    for i, e in enumerate(ents):
        for a in e.aliases:
            if a:
                spans += [(m.start(), m.end(), i) for m in _word_re(a).finditer(text)]
    named = [s for s in spans if ents[s[2]].kind != "topic"]
    return sorted(
        (s, end, i) for s, end, i in spans
        if ents[i].kind == "topic"
        or not any(s2 <= s and end <= e2 and (e2 - s2) > (end - s) and j != i for s2, e2, j in named))


def find_mentions(segs: list[Segment], ents: list[Entity], gap_s: float = 90.0) -> list[Mention]:
    """Where each entity is mentioned. Matches across segment boundaries (captions split names).
    Mentions closer than gap_s to the previous one count as the same stretch of talk."""
    starts, offsets, parts, pos = [], [], [], 0
    for s in segs:
        offsets.append(pos)
        starts.append(s.start)
        parts.append(s.text)
        pos += len(s.text) + 1
    full = " ".join(parts)
    hits_by: dict[int, set[float]] = {}
    for s, _end, i in match_spans(full, ents):
        hits_by.setdefault(i, set()).add(starts[bisect.bisect_right(offsets, s) - 1])
    out = []
    for i, e in enumerate(ents):
        hits = hits_by.get(i)
        if not hits:
            continue
        times, last = [], None
        for t in sorted(hits):
            if last is None or t - last > gap_s:
                times.append(t)
            last = t
        out.append(Mention(e, times, len(hits)))
    order = {"fund": 0, "stock": 1, "topic": 2}
    return sorted(out, key=lambda m: (order[m.entity.kind], m.times[0]))
