"""What the OBS overlay shows: turns a fund report card (nps.compute.scorecard) into small, ready-to-draw scenes.

The overlay page only draws; every number and sentence is made here. One state per running app, kept in memory:
restarting the app clears the screen.
"""

from __future__ import annotations

import re
import threading
from datetime import date

from nps.compute.scorecard import LABELS, PILLARS

CATEGORY_LABELS = {"Multi": "Multi asset", "Small": "Small cap", "Mid": "Mid cap", "Flexi": "Flexi cap",
                   "LM": "Large & mid cap", "Focused": "Focused", "Innovation": "Innovation"}
KINDS = ["card", "pillar", "call", "board", "caught", "hide"]
BOARD_ROWS = 8
_ACRONYMS = {"ITC", "ICICI", "LIC", "UTI", "SBI", "BSE", "NSE", "CSB", "RHI", "KEI", "IRB", "AIA", "MOIL", "SAIL", "GAIL", "BEML",
             "BEL", "HAL", "PI", "SKF", "ABB", "IOL", "CIE", "JIO", "EIH", "REC", "IDFC", "ONGC", "IEX", "UPL", "PGIM", "BOI", "ETF"}
_DROP = re.compile(r"\s*\((?:[^)]*)\)?|\*+|\s+FV (?:INR )?\d+.*$|^EQ - ", re.I)
_TAIL = re.compile(r"[\s,]+(?:ltd|limited|inc|corp|corporation|plc)\.?$", re.I)


def tidy(name: str) -> str:
    """'ZYDUS LIFESCIENCE LTD ( EARLIER CADILLA)' -> 'Zydus Lifescience'; 'SBI SMALL CAP FUND' -> 'SBI Small Cap Fund'."""
    n = re.sub(r"\s+", " ", _DROP.sub("", name)).strip(" .-")
    n = _TAIL.sub("", n).strip(" .-")

    def word(w: str) -> str:
        bare = re.sub(r"\W", "", w)
        if bare in ("AND", "OF", "THE"):
            return w.lower()
        if not bare.isupper() or bare in _ACRONYMS or len(bare) < 2 or not re.search("[AEIOUY]", bare):
            return w
        return w.capitalize()
    return " ".join(word(w) for w in n.split()) or name


def fund_name(name: str) -> str:
    n = tidy(name)
    return re.sub(r"\s+(Allocation )?Fund$", "", n, flags=re.I)


def month_name(m: date) -> str:
    return f"{m:%B %Y}"


def _score(v: float | None) -> int | None:
    return None if v is None else round(v)


def _find(rep: dict, key: str) -> dict:
    f = next((x for x in rep["funds"] if x["key"] == key), None)
    if f is None:
        raise LookupError("that fund is not in this category")
    return f


def screen_calls(f: dict, n: int = 8) -> list[dict]:
    """The calls worth showing: biggest effect first, only clear verdicts."""
    return [c for c in f["calls"] if c["verdict"] != "close"][:n]


def call_text(c: dict) -> dict:
    up = c["side"] > 0
    if c["kind"] == "cash":
        verb = "Raised cash" if up else "Put cash to work"
        what = ""
        after = f"Stocks then moved {c['ret']:+.1f}%"
    else:
        verb = {"NEW": "Bought", "ADD": "Added", "TRIM": "Cut", "EXIT": "Sold all of"}.get(c["status"], "Traded")
        what = tidy(c["name"])
        after = f"It then moved {c['ret']:+.1f}%. The average holding: {c['yardstick']:+.1f}%"
    return {"head": f"{verb} {what}".strip(), "weights": f"{c['w_prev']:.1f}% → {c['w']:.1f}% of the fund", "when": month_name(c["month"]), "after": after}


def build(rep: dict, kind: str, words: dict, *, fund: str | None = None, pillar: str | None = None, index: int = 0,
          mine: set[str] = frozenset()) -> dict:
    """One scene. Raises LookupError with a plain reason when there is nothing to show."""
    base = {"kind": kind, "sub": f"{CATEGORY_LABELS.get(rep['category'], rep['category'])} · {month_name(rep['month'])}", "foot": rep["disclaimer"]}
    if kind == "hide":
        return {"kind": "hide"}
    if kind == "board":
        rows = [x for x in rep["funds"] if x["overall"] is not None]
        if not rows:
            raise LookupError("no fund could be scored this month")
        show = rows[:BOARD_ROWS] + [x for x in rows[BOARD_ROWS:] if x["key"] in mine]
        return {**base, "title": "Fund ranking", "ranked": len(rows),
                "rows": [{"pos": rows.index(x) + 1, "name": fund_name(x["name"]), "score": _score(x["overall"]), "mine": x["key"] in mine} for x in show]}
    if kind == "caught":
        groups = [{"name": tidy(g["name"]), "ret": g["ret"], "what": w, "funds": [{"name": fund_name(f["name"]), "w": f["w"]} for f in g["funds"]]}
                  for w, gs in (("Sector", rep["caught"]["sectors"][:1]), ("Stock", rep["caught"]["stocks"][:2])) for g in gs]
        if not groups:
            raise LookupError("no prices for this month yet")
        return {**base, "title": "Who caught it?", "groups": groups}
    f = _find(rep, fund or "")
    base["title"] = fund_name(f["name"])
    if kind == "card":
        return {**base, "score": _score(f["overall"]), "rank": f["rank"], "rank_of": f["rank_of"], "prev_rank": f.get("prev_rank"),
                "note": None if f["overall"] is not None else ("Portfolio not loaded: results only" if not f["holdings_loaded"] else "Too few scores to rank"),
                "bars": [{"label": LABELS[p], "score": _score(f["pillars"][p]["score"])} for p in PILLARS]}
    if kind == "pillar":
        if pillar not in PILLARS:
            raise LookupError("no such score")
        x = f["pillars"][pillar]
        return {**base, "label": LABELS[pillar], "score": _score(x["score"]), "text": x["text"] or f"Not scored: {x['why']}"}
    cs = screen_calls(f)
    if not cs:
        raise LookupError("no gradeable calls for this fund")
    c = cs[index % len(cs)]
    return {**base, **call_text(c), "verdict": c["verdict"], "stamp": words[c["verdict"]], "index": index % len(cs) + 1, "of": len(cs)}


class Screen:
    """What is on screen now. `version` goes up on every change; the overlay page redraws when it sees a new one."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.version, self.side, self.scene, self.request = 0, "right", {"kind": "hide"}, {}

    def show(self, scene: dict, request: dict, side: str | None = None) -> dict:
        with self._lock:
            self.version += 1
            self.scene, self.request = scene, request
            if side in ("left", "right"):
                self.side = side
            return self.state()

    def state(self) -> dict:
        return {"version": self.version, "side": self.side, "scene": self.scene, "request": self.request}
