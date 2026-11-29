"""`nps content make` and `nps content render`: one video in, a folder of ready-to-post material out."""

from __future__ import annotations

import json
import re
import shutil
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
    from nps.db import get_db

    db = db or get_db()
    gl = glossary.Glossary.load()
    segs = transcript.load(transcript_path)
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

    folder = CONTENT_DIR / f"{month:%Y-%m}-{_slug(title or transcript_path.stem)}"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(transcript_path, folder / f"input_transcript{transcript_path.suffix or '.txt'}")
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
    state = {"month": month.isoformat(), "duration_s": duration, "video_url": video_url, "title": title,
             "mentions": [{"kind": m.entity.kind, "name": m.entity.name, "times": m.times} for m in mentions]}
    (folder / "meta.json").write_text(json.dumps(state, indent=1), encoding="utf-8")

    notes = [f"{len(log)} caption corrections", f"{len(mentions)} funds/stocks/topics found",
             f"fact sheet for {len(sheet)} fund(s)"]
    if missing_talked:
        notes.append("no data this month for: " + ", ".join(f["display_name"] for f in missing_talked))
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
    raw = (folder / "response.json").read_text(encoding="utf-8").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)  # tolerate a pasted reply wrapped in a code block
    data = json.loads(raw)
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
        sh += [f"## {i}. {s['title']}  ({s['start']} – {s['end']})", f"- On-screen hook (English): **{s['hook_en']}**",
               f"- On-screen hook (Hinglish): **{s['hook_hinglish']}**", f"- Caption: {s['caption']}", f"- Why it works: {s['why']}", ""]
    (folder / "shorts.md").write_text("\n".join(sh), encoding="utf-8")

    # --- Social ----------------------------------------------------------------------------------
    x = [p.replace("[VIDEO_LINK]", link) for p in data.get("x_thread", [])]
    so = ["# Social posts", "", "## X thread", *(f"{i}/{len(x)}\n{p}\n" for i, p in enumerate(x, 1)),
          "## Instagram carousel", *(f"**Slide {i}: {s['headline']}**\n{s['body']}\n" for i, s in enumerate(data.get("instagram_carousel", []), 1)),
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
        co += [f"## {f['time']}", f"- Said: \"{f['said']}\"", f"- Why it's a risk: {f['issue']}", f"- Neutral wording: {f['suggest']}", ""]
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
