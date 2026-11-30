"""Live annotator: which funds and holdings a spoken sentence names, with the exact numbers for each, and the
session logs the browser script saves.

Names and matching rules are the video pipeline's (nps.content.glossary): caption corrections first, whole-word
matching, longest name wins. Numbers are the fact sheet's (nps.content.facts.move_row on mart_holding_change),
so a card on screen, a post card and a fact sheet can never disagree.

Card data shapes (what /api/annotate returns and what a session log stores):
  move    {fund, scheme_key, holding, group, status, w_prev, w, flow_cr, dq_pct, month, prev_month}
          w_prev / w = % of the fund before / now; flow_cr = ₹ crore bought (+) or sold (−) at the month-end
          price; dq_pct = change in units, % (None for NEW / EXIT or a negligible base).
  fund    {type: "fund", fund, scheme_key, month, prev_month, aum_cr, aum_prev_cr, moves: [move]}
          or {type: "fund", fund, scheme_key, month, no_data: true} when the fund's file for that month isn't loaded.
  holding {type: "holding", holding, month, rows: [move]}: one row per fund in scope that held it this month or
          last, biggest ₹ flow first.
Topics (gold, cash...) have no card.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import sqlalchemy as sa
from pydantic import BaseModel, Field, ValidationError, field_validator

from nps import config
from nps.content import facts, glossary
from nps.content.transcript import Segment

IST = timezone(timedelta(hours=5, minutes=30))
FUND_CARD_MOVES = 5  # biggest stock/ETF/REIT moves shown on a fund's card
MAX_SESSION_BYTES = 2_000_000
_CACHE_TTL_S = 300
_cache: dict[tuple, tuple[float, "EntityIndex"]] = {}


def parse_month(s: str) -> date:
    """'2026-10' or '2026-10-01' -> date(2026, 10, 1). Anything else raises ValueError."""
    m = re.fullmatch(r"(\d{4})-(\d{2})(?:-\d{2})?", s.strip())
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError(f"month must look like 2026-10, not {s!r}")
    return date(int(m.group(1)), int(m.group(2)), 1)


def _iso(d) -> str | None:
    return None if d is None else (d if isinstance(d, date) else date.fromisoformat(str(d))).isoformat()


def move_card(fund: str, scheme_key: str, r) -> dict:
    mv = facts.move_row(r)
    return {"fund": fund, "scheme_key": scheme_key, "holding": mv.name, "group": mv.group, "status": mv.status,
            "w_prev": mv.w_prev, "w": mv.w, "flow_cr": mv.flow_cr, "dq_pct": mv.dq_pct,
            "month": _iso(r.month), "prev_month": _iso(r.prev_month)}


class EntityIndex:
    """Every fund and holding in scope for one month and category, with aliases and card data."""

    def __init__(self, db, month: date, category: str | None):
        self.month, self.category = month, category
        self.glossary = glossary.Glossary.load()
        present, missing, instruments = facts.scope(db, month, category, None)
        self.entities = glossary.build_entities(present + missing, instruments, self.glossary)
        names = {f["scheme_key"]: f["display_name"] for f in present + missing}
        loaded = {f["scheme_key"] for f in present}

        # Holdings: every mart row this month for the instruments we match on, in the funds in scope.
        rows_by_id: dict[int, list[dict]] = {}
        if loaded:
            t, m = db.t, db.t.mart_holding_change
            ids = {i for e in self.entities for i in e.ids}
            with db.engine.connect() as c:
                rows = c.execute(
                    sa.select(m, t.instrument.c.name, t.instrument.c.asset_type)
                    .join(t.instrument, t.instrument.c.instrument_id == m.c.instrument_id)
                    .where(m.c.scheme_key.in_(sorted(loaded)), m.c.month == month,
                           m.c.instrument_id.in_(sorted(ids)))).all()
            for r in rows:
                rows_by_id.setdefault(r.instrument_id, []).append(move_card(names[r.scheme_key], r.scheme_key, r))

        self.cards: list[dict | None] = []
        for e in self.entities:
            if e.kind == "fund":
                self.cards.append(self._fund_card(db, e, names, loaded))
            elif e.kind == "stock":
                rows = [x for i in sorted(e.ids) for x in rows_by_id.get(i, [])]
                rows.sort(key=lambda x: (-abs(x["flow_cr"] or 0), x["fund"]))
                self.cards.append({"type": "holding", "holding": e.name, "month": month.isoformat(), "rows": rows})
            else:
                self.cards.append(None)

    def _fund_card(self, db, e, names, loaded) -> dict:
        if e.key not in loaded:
            return {"type": "fund", "fund": e.name, "scheme_key": e.key, "month": self.month.isoformat(), "no_data": True}
        ff = facts.fund_facts(db, e.key, names[e.key], self.month, top_main=FUND_CARD_MOVES, top_debt=0)
        return {"type": "fund", "fund": ff.name, "scheme_key": ff.scheme_key, "month": self.month.isoformat(),
                "prev_month": _iso(ff.prev_month), "aum_cr": round(ff.aum_cr),
                "aum_prev_cr": None if ff.aum_prev_cr is None else round(ff.aum_prev_cr),
                "moves": [{"fund": ff.name, "scheme_key": ff.scheme_key, "holding": mv.name, "group": mv.group,
                           "status": mv.status, "w_prev": mv.w_prev, "w": mv.w, "flow_cr": mv.flow_cr, "dq_pct": mv.dq_pct,
                           "month": self.month.isoformat(), "prev_month": _iso(ff.prev_month)} for mv in ff.moves]}

    def entity_json(self, i: int, said: list[str] | None = None) -> dict:
        e = self.entities[i]
        out = {"id": i, "kind": e.kind, "name": e.name, "key": e.key,
               "aliases": sorted(e.aliases, key=lambda a: (-len(a), a)), "card": self.cards[i]}
        if said is not None:
            out["said"] = said
        return out

    def all_json(self) -> list[dict]:
        return [self.entity_json(i) for i in range(len(self.entities))]

    def match(self, text: str) -> dict:
        """Caption corrections first, then every entity the text names (longest name wins), in spoken order."""
        fixed, log = glossary.correct([Segment(0, text)], self.glossary.corrections)
        corrected = fixed[0].text
        said: dict[int, list[str]] = {}
        for s, end, i in glossary.match_spans(corrected, self.entities):
            phrase = corrected[s:end]
            if phrase not in said.setdefault(i, []):
                said[i].append(phrase)
        for i, ph in said.items():  # "Canara" inside "Canara Robeco" (same fund) is one mention
            said[i] = [p for p in ph if not any(p != q and p.lower() in q.lower() for q in ph)]
        return {"text": text, "corrected": corrected,
                "corrections": [{"before": a, "after": b} for _t, a, b in log],
                "entities": [self.entity_json(i, ph) for i, ph in said.items()]}

    def find(self, kind: str, name: str, key: str | None) -> int | None:
        """Index of the entity a saved session refers to (funds by scheme key, others by name)."""
        for i, e in enumerate(self.entities):
            if e.kind == kind and ((kind == "fund" and key and e.key == key) or e.name == name):
                return i
        return None


def entity_index(db, month: date, category: str | None) -> EntityIndex:
    """Cached for a few minutes per database, month, category and word-list version (matching runs per sentence)."""
    g = glossary.GLOSSARY_PATH
    stamp = g.stat().st_mtime_ns if g.exists() else 0
    key = (id(db), str(db.engine.url), month, category, str(g), stamp)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _CACHE_TTL_S:
        return hit[1]
    idx = EntityIndex(db, month, category)
    if len(_cache) > 16:
        _cache.clear()
    _cache[key] = (time.monotonic(), idx)
    return idx


# --- Session logs --------------------------------------------------------------------------------------------

SESSION_ID = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{4}-[a-z0-9]+(?:-[a-z0-9]+)*$")


class EntityHit(BaseModel):
    kind: Literal["fund", "stock", "topic"]
    name: str = Field(min_length=1, max_length=200)
    key: str | None = Field(default=None, max_length=120)
    said: list[str] = Field(default_factory=list, max_length=20)
    card: dict | None = None


class Utterance(BaseModel):
    t_seconds: float = Field(ge=0, le=24 * 3600)
    text: str = Field(min_length=1, max_length=4000)
    page_url: str = Field(default="", max_length=600)
    page_title: str = Field(default="", max_length=300)
    entities: list[EntityHit] = Field(default_factory=list, max_length=60)

    @field_validator("page_url")
    @classmethod
    def _web_address(cls, v: str) -> str:
        if v and not re.match(r"^https?://", v):
            raise ValueError("page_url must be a web address (http or https)")
        return v


class Session(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    month: str
    category: str | None = Field(default=None, pattern=r"^[A-Za-z]{1,20}$")
    started_at: datetime
    source: str = Field(default="typed", pattern=r"^[a-z0-9_-]{1,40}$")
    utterances: list[Utterance] = Field(min_length=1, max_length=5000)

    @field_validator("month")
    @classmethod
    def _month(cls, v: str) -> str:
        return f"{parse_month(v):%Y-%m}"


class SessionError(ValueError):
    """A session log that can't be saved; the message says why in plain words."""


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50].strip("-") or "session"


def parse_session(raw: bytes | str) -> Session:
    if len(raw) > MAX_SESSION_BYTES:
        raise SessionError(f"Session is too large ({len(raw):,} bytes; the limit is {MAX_SESSION_BYTES:,}). "
                           "Stop and save sessions more often.")
    try:
        return Session.model_validate_json(raw)
    except ValidationError as e:
        errs = e.errors()
        first = "; ".join(f"{'.'.join(str(x) for x in er['loc']) or 'body'}: {er['msg']}" for er in errs[:3])
        more = f" (and {len(errs) - 3} more)" if len(errs) > 3 else ""
        raise SessionError(f"Session log is not in the expected shape: {first}{more}") from None


def save_session(s: Session, folder: Path | None = None) -> Path:
    """Write content/sessions/<yyyy-mm-dd-hhmm>-<slug>.json (time in IST). Never overwrites: adds -2, -3..."""
    folder = folder or config.SESSIONS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    started = s.started_at if s.started_at.tzinfo else s.started_at.replace(tzinfo=IST)
    base = f"{started.astimezone(IST):%Y-%m-%d-%H%M}-{slug(s.title)}"
    sid, n = base, 1
    while (folder / f"{sid}.json").exists():
        n += 1
        sid = f"{base}-{n}"
    assert SESSION_ID.match(sid), sid
    data = {"id": sid, "saved_at": datetime.now(IST).isoformat(timespec="seconds"), "format": 1,
            **s.model_dump(mode="json")}
    path = folder / f"{sid}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def session_path(session_id: str, folder: Path | None = None) -> Path:
    """The file of one session, refusing anything that isn't a plain session id (no paths)."""
    folder = folder or config.SESSIONS_DIR
    if not SESSION_ID.match(session_id) or not (folder / f"{session_id}.json").is_file():
        raise FileNotFoundError(session_id)
    return folder / f"{session_id}.json"


def load_session(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    Session.model_validate(data)  # same checks as on save
    data["id"] = path.stem
    return data


def list_sessions(folder: Path | None = None, posts: Path | None = None) -> list[dict]:
    folder, posts = folder or config.SESSIONS_DIR, posts or config.POSTS_DIR
    out = []
    for p in sorted(folder.glob("*.json"), key=lambda p: p.stem, reverse=True) if folder.exists() else []:
        if not SESSION_ID.match(p.stem):
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        utts = d.get("utterances") or []
        named = {(e.get("kind"), e.get("name")) for u in utts for e in u.get("entities", [])}
        out.append({"id": p.stem, "title": d.get("title"), "month": d.get("month"), "category": d.get("category"),
                    "started_at": d.get("started_at"), "source": d.get("source"), "utterances": len(utts),
                    "entities": len(named), "posts_done": (posts / p.stem / "DONE").exists()})
    return out


def card_moves(card: dict | None) -> list[dict]:
    """All move rows on a card, whatever its type (used for comparisons and number checks)."""
    if not card:
        return []
    return card.get("moves") or card.get("rows") or []

