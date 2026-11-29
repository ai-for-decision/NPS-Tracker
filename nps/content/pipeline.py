"""`nps content make` and `nps content render`: one video in, a folder of ready-to-post material out."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from nps import config
from nps.content import checks, facts, generate, glossary, transcript
from nps.content.transcript import fmt_time

CONTENT_DIR = config.REPORTS_DIR / "content"
YOUTUBE_DESCRIPTION_LIMIT = 5000


@dataclass
class MakeResult:
    folder: Path
    ai: str  # "api" | "prompt" (waiting for a pasted reply)
    notes: list[str]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "video"


def _mentions_md(mentions: list[glossary.Mention], max_times: int = 4) -> str:
    heads = {"fund": "Funds", "stock": "Stocks & holdings", "topic": "Topics"}
    out, last = [], None
    for m in mentions:
        if m.entity.kind != last:
            out.append(f"\n{heads[m.entity.kind]}")
            last = m.entity.kind
        out.append(f"- {m.entity.name}: " + ", ".join(fmt_time(t) for t in m.times[:max_times]))
    return "\n".join(out).strip()


def make(transcript_path: Path, month: date, category: str | None, schemes: list[str] | None,
         title: str, video_url: str, use_ai: bool, db=None) -> MakeResult:
    return make_text(transcript_path.read_text(encoding="utf-8"), transcript_path.name, month, category, schemes,
                     title or transcript_path.stem, video_url, use_ai, db)


def make_text(text: str, source_name: str, month: date, category: str | None, schemes: list[str] | None,
              title: str, video_url: str, use_ai: bool, db=None) -> MakeResult:
    """Same as make(), from transcript text (what the Content studio page sends)."""
    from nps.db import get_db

    db = db or get_db()
    gl = glossary.Glossary.load()
    segs = transcript.parse(text)
    if not segs:
        raise ValueError("No timed lines found. Paste the transcript with its timestamps (e.g. '1:05' lines), "
                         "or upload an .srt / .vtt subtitle file.")
    duration = segs[-1].start + 5
    fixed, log = glossary.correct(segs, gl.corrections)

    present, missing, instruments = facts.scope(db, month, category, schemes)
    ents = glossary.build_entities(present + missing, instruments, gl)
    mentions = glossary.find_mentions(fixed, ents)
    # Fact sheet for the funds actually discussed (all funds in scope if none is named).
    # A fund named once in passing (e.g. in a returns table) doesn't get a fact sheet.
    talked = {m.entity.key for m in mentions if m.entity.kind == "fund" and m.hits >= 2}
    chosen = [f for f in present if f["scheme_key"] in talked] or present
    missing_talked = [f for f in missing if f["scheme_key"] in talked]
    named_ids = {i for m in mentions if m.entity.kind == "stock" for i in m.entity.ids}
    sheet = [facts.fund_facts(db, f["scheme_key"], f["display_name"], month, named_ids) for f in chosen]
    facts_md = facts.to_markdown(sheet, missing_talked)

    folder = CONTENT_DIR / f"{month:%Y-%m}-{_slug(title or Path(source_name).stem)}"
    folder.mkdir(parents=True, exist_ok=True)
    for stale in ("response.json", "result.json", "usage.json"):  # a re-run starts the AI step afresh
        (folder / stale).unlink(missing_ok=True)
    suffix = Path(source_name).suffix if Path(source_name).suffix in (".txt", ".srt", ".vtt", ".json") else ".txt"
    (folder / f"input_transcript{suffix}").write_text(text, encoding="utf-8")
    timed = transcript.as_timed_text(fixed)
    (folder / "transcript_corrected.txt").write_text(timed + "\n", encoding="utf-8")
    (folder / "corrections.md").write_text(
        "# Caption corrections applied\n\nFrom content/glossary.yaml. Check none of these is wrong for this video.\n\n"
        + ("\n".join(f"- {fmt_time(t)}: \"{a}\" → \"{b}\"" for t, a, b in log) or "None.") + "\n", encoding="utf-8")
    (folder / "mentions.md").write_text("# Where each fund, stock and topic is mentioned\n\n" + _mentions_md(mentions) + "\n",
                                        encoding="utf-8")
    (folder / "facts.md").write_text(f"# Fact sheet: {month:%B %Y}\n\nFrom the local database (fund disclosures).\n\n"
                                     + facts_md + "\n", encoding="utf-8")
    meta = {"title (working)": title, "video link": video_url, "data month": f"{month:%B %Y}",
            "length": fmt_time(duration), "funds discussed": ", ".join(f["display_name"] for f in chosen)}
    user_msg = generate.build_user_message(meta, facts_md, _mentions_md(mentions), timed)
    (folder / "prompt_for_claude.md").write_text(generate.prompt_file_text(user_msg), encoding="utf-8")
    notes = [f"{len(log)} caption corrections", f"{len(mentions)} funds/stocks/topics found",
             f"fact sheet for {len(sheet)} fund(s)"]
    if missing_talked:
        notes.append("no data this month for: " + ", ".join(f["display_name"] for f in missing_talked))
    state = {"month": month.isoformat(), "duration_s": duration, "video_url": video_url, "title": title,
             "category": category, "source_name": source_name, "notes": notes,
             "funds": [f["display_name"] for f in chosen], "missing_funds": [f["display_name"] for f in missing_talked],
             "mentions": [{"kind": m.entity.kind, "name": m.entity.name, "times": m.times} for m in mentions]}
    (folder / "meta.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
    if not use_ai or not generate.has_credentials():
        if use_ai:
            notes.append("no Claude API credentials found: paste prompt_for_claude.md into Claude, save the reply as response.json, then run render")
        return MakeResult(folder, "prompt", notes)

    data, usage = generate.call_claude(user_msg)
    (folder / "response.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    (folder / "usage.json").write_text(json.dumps(usage, indent=1), encoding="utf-8")
    notes += render(folder)
    return MakeResult(folder, "api", notes)


def render(folder: Path) -> list[str]:
    """Build the ready-to-post files from response.json (from the API, or pasted from Claude)."""
    state = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    data = parse_reply((folder / "response.json").read_text(encoding="utf-8"))
    gl = glossary.Glossary.load()
    month = date.fromisoformat(state["month"])
    link = state.get("video_url") or "[VIDEO_LINK]"

    chapters, ch_notes = checks.fix_chapters(data.get("chapters", []), state["duration_s"])
    known = checks.known_numbers((folder / "facts.md").read_text(encoding="utf-8"),
                                 (folder / "transcript_corrected.txt").read_text(encoding="utf-8"))

    # --- YouTube ---------------------------------------------------------------------------------
    jump = []
    for m in state["mentions"]:
        if m["kind"] in ("fund", "stock"):
            jump.append(f"{m['name']}: " + ", ".join(fmt_time(t) for t in m["times"][:3]))
    hashtags = " ".join("#" + h.lstrip("#").replace(" ", "") for h in data.get("hashtags", []))

    def description(jump_lines: list[str]) -> str:
        parts = [data.get("hook_summary", "").strip(), data.get("description_intro", "").strip()]
        if data.get("key_takeaways"):
            parts.append("In this video:\n" + "\n".join(f"• {k}" for k in data["key_takeaways"]))
        parts.append("CHAPTERS\n" + "\n".join(f"{fmt_time(t)} {title}" for t, title in chapters))
        if jump_lines:
            parts.append("JUMP TO A FUND OR STOCK\n" + "\n".join(jump_lines))
        parts.append(f"Data: each fund's public monthly portfolio disclosure for {month:%B %Y}.")
        parts.append("Disclaimer: " + gl.disclaimer)
        if hashtags:
            parts.append(hashtags)
        return "\n\n".join(p for p in parts if p)

    desc = description(jump)
    while len(desc) > YOUTUBE_DESCRIPTION_LIMIT and jump:
        jump = jump[:-1]
        desc = description(jump)

    yt = ["# YouTube", "", "## Title options", *(f"{i}. {t}" for i, t in enumerate(data.get("titles", []), 1)),
          "", "## Thumbnail text options", *(f"- {t}" for t in data.get("thumbnail_text", [])),
          "", f"## Description (paste as is, {len(desc)} of {YOUTUBE_DESCRIPTION_LIMIT} characters)", "", "```", desc, "```"]
    (folder / "youtube.md").write_text("\n".join(yt) + "\n", encoding="utf-8")
    (folder / "chapters.txt").write_text("\n".join(f"{fmt_time(t)} {title}" for t, title in chapters) + "\n", encoding="utf-8")

    # --- Shorts / Reels --------------------------------------------------------------------------
    sh = ["# Shorts & Reels clips", "", "Cut each clip from the full recording between the two times.", ""]
    for i, s in enumerate(data.get("shorts", []), 1):
        g = lambda k: s.get(k, "")
        sh += [f"## {i}. {g('title')}  ({g('start')} – {g('end')})", f"- On-screen hook (English): **{g('hook_en')}**",
               f"- On-screen hook (Hinglish): **{g('hook_hinglish')}**", f"- Caption: {g('caption')}", f"- Why it works: {g('why')}", ""]
    (folder / "shorts.md").write_text("\n".join(sh), encoding="utf-8")

    # --- Social ----------------------------------------------------------------------------------
    x = [p.replace("[VIDEO_LINK]", link) for p in data.get("x_thread", [])]
    so = ["# Social posts", "", "## X thread", *(f"{i}/{len(x)}\n{p}\n" for i, p in enumerate(x, 1)),
          "## Instagram carousel", *(f"**Slide {i}: {s.get('headline', '')}**\n{s.get('body', '')}\n" for i, s in enumerate(data.get("instagram_carousel", []), 1)),
          "## Instagram caption", data.get("instagram_caption", ""), "", "## Threads", data.get("threads_post", ""), "",
          "## LinkedIn", data.get("linkedin_post", "").replace("[VIDEO_LINK]", link), ""]
    (folder / "social.md").write_text("\n".join(so), encoding="utf-8")

    # --- On-screen cards (for the OBS overlay, v2) ------------------------------------------------
    cards = data.get("on_screen_cards", [])
    (folder / "on_screen_cards.json").write_text(json.dumps(cards, indent=1, ensure_ascii=False), encoding="utf-8")

    # --- Compliance -------------------------------------------------------------------------------
    co = ["# Compliance check", "", "Statements in the video that could read as advice or as a judgement of a named fund. "
          "Consider cutting or rewording them before publishing.", ""]
    for f in data.get("compliance_flags", []):
        co += [f"## {f.get('time', '')}", f"- Said: \"{f.get('said', '')}\"", f"- Why it's a risk: {f.get('issue', '')}",
               f"- Neutral wording: {f.get('suggest', '')}", ""]
    if not data.get("compliance_flags"):
        co.append("Nothing flagged.")
    (folder / "compliance.md").write_text("\n".join(co), encoding="utf-8")

    # --- Checks -----------------------------------------------------------------------------------
    written = "\n".join([desc, "\n".join(x), json.dumps(data.get("instagram_carousel", []), ensure_ascii=False),
                         data.get("instagram_caption", ""), data.get("threads_post", ""), data.get("linkedin_post", ""),
                         json.dumps(cards, ensure_ascii=False), "\n".join(data.get("titles", []))])
    untraced = checks.untraced_numbers(written, known)
    long_x = [i for i, p in enumerate(x, 1) if len(p) > 280]
    ck = ["# Checks (by code)", "", "## Chapters", *(f"- {n}" for n in ch_notes or ["All valid for YouTube."]), "",
          "## Numbers not found in the fact sheet or the transcript",
          *(f"- {n}" for n in untraced or ["None: every number traces to the fact sheet or the transcript."]), "",
          "## Length limits",
          f"- YouTube description: {len(desc)} / {YOUTUBE_DESCRIPTION_LIMIT} characters"
          + (" — OVER THE LIMIT: YouTube will refuse it; shorten the intro or takeaways" if len(desc) > YOUTUBE_DESCRIPTION_LIMIT else ""),
          f"- X posts over 280 characters: {', '.join(map(str, long_x)) or 'none'}", ""]
    (folder / "checks.md").write_text("\n".join(ck), encoding="utf-8")

    result = {
        "titles": data.get("titles", []), "thumbnail_text": data.get("thumbnail_text", []),
        "description": desc, "description_limit": YOUTUBE_DESCRIPTION_LIMIT,
        "chapters": [{"start": fmt_time(t), "title": title} for t, title in chapters],
        "key_takeaways": data.get("key_takeaways", []), "shorts": data.get("shorts", []), "x_thread": x,
        "instagram_carousel": data.get("instagram_carousel", []), "instagram_caption": data.get("instagram_caption", ""),
        "threads_post": data.get("threads_post", ""), "linkedin_post": data.get("linkedin_post", "").replace("[VIDEO_LINK]", link),
        "hashtags": data.get("hashtags", []), "on_screen_cards": cards, "compliance_flags": data.get("compliance_flags", []),
        "checks": {"chapter_fixes": ch_notes, "untraced_numbers": untraced, "description_chars": len(desc),
                   "x_posts_over_280": long_x},
    }
    (folder / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")

    start = ["# Start here", "", f"Material for: {state.get('title') or folder.name}", "",
             "| File | What it is |", "|---|---|",
             "| youtube.md | Title options, thumbnail text, full description with chapters (paste into YouTube) |",
             "| chapters.txt | Chapters only |",
             "| shorts.md | Clips to cut for Shorts / Reels, with English and Hinglish hooks |",
             "| social.md | X thread, Instagram carousel + caption, Threads, LinkedIn |",
             "| compliance.md | Lines to reword or cut before publishing |",
             "| checks.md | Automatic checks: chapters, numbers, lengths. Read this first |",
             "| facts.md | The exact numbers used (from your database) |",
             "| mentions.md | Where every fund, stock and topic comes up |",
             "| corrections.md | Caption words that were corrected |",
             "| on_screen_cards.json | Cards for the on-screen overlay (next version) |", "",
             f"Checks: {len(ch_notes)} chapter fix(es), {len(untraced)} number(s) to verify, "
             f"{len(data.get('compliance_flags', []))} compliance flag(s)."]
    (folder / "START_HERE.md").write_text("\n".join(start) + "\n", encoding="utf-8")
    return [f"{len(chapters)} chapters ({len(ch_notes)} fixed)", f"{len(untraced)} number(s) to verify",
            f"{len(data.get('compliance_flags', []))} compliance flag(s)"]


class ReplyError(ValueError):
    """A pasted Claude reply that can't be used; the message says why in plain words."""


_EXPECTED = ("titles", "chapters", "description_intro", "x_thread")


def parse_reply(raw: str) -> dict:
    """Read Claude's reply: plain JSON, JSON in a ```code block```, or JSON with a sentence before/after it."""
    raw = raw.strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0:
        raise ReplyError("That doesn't look like Claude's reply: no JSON found. Copy Claude's whole answer (it starts with {).")
    if end <= start:
        end = len(raw) - 1  # no closing brace: let the parser say where it stops
    try:
        data = json.loads(raw[start:end + 1])
    except json.JSONDecodeError as e:
        raise ReplyError(f"Claude's reply is cut off or not valid JSON (near character {e.pos}). "
                         "Copy the whole answer again; if Claude stopped early, ask it to 'continue'.") from e
    if not isinstance(data, dict) or not any(k in data for k in _EXPECTED):
        raise ReplyError("That JSON isn't a reply to this prompt (no titles, chapters or posts in it).")
    return data


def save_reply(folder: Path, raw: str) -> list[str]:
    """Check a pasted reply, store it as response.json and build the outputs."""
    data = parse_reply(raw)
    (folder / "response.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return render(folder)


_ID = re.compile(r"^[0-9]{4}-[0-9]{2}-[a-z0-9-]{1,60}$")


def run_folder(run_id: str) -> Path:
    """The folder of one run, refusing anything that isn't a plain run id (no paths)."""
    if not _ID.match(run_id) or not (CONTENT_DIR / run_id / "meta.json").exists():
        raise FileNotFoundError(run_id)
    return CONTENT_DIR / run_id


def _read(folder: Path, name: str) -> str | None:
    p = folder / name
    return p.read_text(encoding="utf-8") if p.exists() else None


def run_summary(folder: Path) -> dict:
    state = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    return {"id": folder.name, "title": state.get("title") or folder.name, "month": state["month"],
            "status": "ready" if (folder / "result.json").exists() else "waiting",
            "updated": max(p.stat().st_mtime for p in folder.iterdir()), "funds": state.get("funds", [])}


def list_runs() -> list[dict]:
    if not CONTENT_DIR.exists():
        return []
    runs = [run_summary(f) for f in CONTENT_DIR.iterdir() if (f / "meta.json").exists() and _ID.match(f.name)]
    return sorted(runs, key=lambda r: -r["updated"])


def run_detail(folder: Path) -> dict:
    state = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    result = _read(folder, "result.json")
    usage = _read(folder, "usage.json")
    return {**run_summary(folder), "video_url": state.get("video_url", ""), "category": state.get("category"),
            "duration": fmt_time(state["duration_s"]), "notes": state.get("notes", []),
            "missing_funds": state.get("missing_funds", []), "mentions": state.get("mentions", []),
            "facts_md": _read(folder, "facts.md"), "mentions_md": _read(folder, "mentions.md"),
            "corrections_md": _read(folder, "corrections.md"), "prompt": _read(folder, "prompt_for_claude.md"),
            "result": json.loads(result) if result else None, "usage": json.loads(usage) if usage else None}
