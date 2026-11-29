"""AI step: turn transcript + fact sheet into titles, chapters, description text and social posts.

Two ways to run it:
  - With Claude API credentials (ANTHROPIC_API_KEY or `ant auth login`): called directly.
  - Without: the full request is written to prompt_for_claude.md. Paste it into Claude (claude.ai),
    save the JSON reply as response.json in the same folder, then run `nps content render <folder>`.

The AI writes words only. Numbers must come from the fact sheet (checked afterwards in checks.py);
chapters, the jump-to index and the disclaimer are assembled and validated by code.
"""

from __future__ import annotations

import json

MODEL = "claude-opus-5-5"

_STR = {"type": "string"}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _arr(item: dict) -> dict:
    return {"type": "array", "items": item}


SCHEMA = _obj({
    "titles": _arr(_STR),
    "thumbnail_text": _arr(_STR),
    "hook_summary": _STR,
    "chapters": _arr(_obj({"start": _STR, "title": _STR})),
    "description_intro": _STR,
    "key_takeaways": _arr(_STR),
    "shorts": _arr(_obj({"start": _STR, "end": _STR, "title": _STR, "hook_en": _STR, "hook_hinglish": _STR,
                         "caption": _STR, "why": _STR})),
    "on_screen_cards": _arr(_obj({"start": _STR, "fund": _STR, "headline": _STR, "lines": _arr(_STR)})),
    "x_thread": _arr(_STR),
    "instagram_carousel": _arr(_obj({"headline": _STR, "body": _STR})),
    "instagram_caption": _STR,
    "threads_post": _STR,
    "linkedin_post": _STR,
    "hashtags": _arr(_STR),
    "compliance_flags": _arr(_obj({"time": _STR, "said": _STR, "issue": _STR, "suggest": _STR})),
})

SYSTEM = """You turn a monthly Indian mutual-fund review video into publishing material for its YouTube channel and social accounts.

The channel reviews what mutual fund managers bought and sold each month, from the funds' public monthly portfolio disclosures. Audience: Indian retail investors, from beginners with SIPs to experienced do-it-yourself investors. Long-form content is in English; short-form hooks also get a Hinglish version (natural Hindi-English mix in Latin script, the way people talk, not formal Hindi).

You receive: video details, a FACT SHEET (exact numbers from the funds' disclosures), a list of where each fund/stock/topic is mentioned, and the timestamped transcript (auto-captions, already corrected for known name errors; it is unscripted speech).

Hard rules
1. Numbers: use only numbers that appear in the FACT SHEET or that the speaker clearly says in the transcript. Prefer the FACT SHEET when both exist. Never compute new figures, never round differently than given, never invent dates or returns. If a number isn't available, write the point without a number.
2. Compliance: the channel is NOT registered with SEBI as an investment adviser or research analyst. Describe what funds did and what the data shows; never tell viewers to buy, sell, hold, switch, or that a fund/stock is good or bad to own. No price targets, no predictions. Opinions in the speaker's words that sound like advice or judgement of a named fund manager go in compliance_flags (with a neutral rewording) and must not be repeated in any output.
3. Timestamps: use m:ss or h:mm:ss taken from the transcript lines. Chapters must start at 0:00, be in order, at least 30 seconds apart, and each must name what is actually discussed there (fund + the move or theme). 8-16 chapters for a 30+ minute video.
4. Say what happened plainly and specifically ("<fund> raised its silver ETF from <a>% to <b>% of the fund", with the numbers from the FACT SHEET), not vague hype. No emojis except at most one per social post. No clickbait that the video doesn't support.
5. Funds listed under "no data for this month" have no numbers: mention them only as the speaker does.

Outputs
- titles: 3 YouTube titles, under 70 characters, lead with the most surprising concrete finding, then the topic and month (e.g. "... | Multi-Asset Funds Oct 2026").
- thumbnail_text: 3 options of 2-5 words each.
- hook_summary: 2 sentences for the first lines of the description (what a viewer learns).
- chapters: as rule 3.
- description_intro: 3-5 short sentences after the hook: what the video covers and for whom. No hashtags, no chapters (added by code).
- key_takeaways: 4-6 one-line factual takeaways.
- shorts: 4-6 clips of 30-60 seconds from the transcript that stand alone (a surprising move, a lesson, a personal story). start/end from transcript times. hook_en and hook_hinglish are the on-screen first line (under 10 words). caption is the post caption. why = why this clip works.
- on_screen_cards: one card each time the video starts discussing a fund's specific move: start time, fund, headline (under 8 words), 2-4 short lines with FACT SHEET numbers.
- x_thread: 5-8 posts, each under 270 characters, first post is the hook, last post links to the video as [VIDEO_LINK].
- instagram_carousel: 6-8 slides (headline under 8 words, body under 30 words); first slide is the hook, last slide says where to watch the full review.
- instagram_caption, threads_post (a conversation starter that ends with a question), linkedin_post (professional, 120-200 words).
- hashtags: 8-12, relevant to this video's actual content.
- compliance_flags: every statement in the transcript that reads as advice, a recommendation, or a judgement of a named fund/manager, with time, what was said, why it's a risk, and a neutral rewording.

Reply with JSON only, matching the schema."""


def build_user_message(meta: dict, facts_md: str, mentions_md: str, timed_transcript: str) -> str:
    lines = [
        "VIDEO DETAILS",
        *(f"- {k}: {v}" for k, v in meta.items() if v),
        "",
        "FACT SHEET (exact numbers; use only these)",
        facts_md,
        "",
        "WHERE THINGS ARE MENTIONED (first time of each stretch of talk)",
        mentions_md,
        "",
        "TRANSCRIPT",
        timed_transcript,
    ]
    return "\n".join(lines)


def prompt_file_text(user_message: str) -> str:
    return "\n\n".join([
        "Paste everything below this line into Claude. Save Claude's reply (the JSON only) as response.json "
        "in this folder, then run:  nps content render <this folder>",
        "-----",
        SYSTEM,
        "JSON schema for the reply:",
        json.dumps(SCHEMA, indent=1),
        "-----",
        user_message,
    ])


class GenerationError(RuntimeError):
    pass


def has_credentials() -> bool:
    """True if the Anthropic SDK can find credentials (API key, auth token, or an `ant auth login` profile)."""
    import os
    from pathlib import Path

    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


def call_claude(user_message: str) -> tuple[dict, dict]:
    """Returns (parsed JSON, usage info). Raises GenerationError with a plain-English reason."""
    import anthropic

    client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=32000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user_message}],
        )
    except anthropic.AuthenticationError as e:
        raise GenerationError("Claude API: the API key or login was not accepted.") from e
    except anthropic.RateLimitError as e:
        raise GenerationError("Claude API: rate limited; try again in a minute.") from e
    except anthropic.APIStatusError as e:
        raise GenerationError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise GenerationError("Claude API: no connection (check the internet).") from e

    if resp.stop_reason == "refusal":
        raise GenerationError("Claude declined this request" + (f": {resp.stop_details.explanation}" if resp.stop_details else ""))
    if resp.stop_reason == "max_tokens":
        raise GenerationError("Claude's reply was cut off (too long). Try again; if it repeats, shorten the transcript.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise GenerationError("Claude's reply was not valid JSON.") from e
    u = resp.usage
    usage = {"model": resp.model, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
             "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", None), "request_id": resp._request_id}
    return data, usage
