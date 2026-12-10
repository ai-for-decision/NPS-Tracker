"""`nps annotate posts <session.json>`: a saved live session -> branded card images + a prompt for Claude.

Output folder content/posts/<session id>/:
  01-title.png, 02-…png (one card per fund or holding named, in the order first named), NN-closing.png
  cards.json            the exact card data drawn on each image
  facts.md              the same numbers as a table: the ONLY numbers the posts may use
  prompt_for_claude.md  instructions + facts + the session's timeline; Claude writes posts.md from it
After Claude writes posts.md, `nps annotate check <folder>` lists any number not in facts.md and checks the
chapters and lengths (checks.md). Nothing is ever posted anywhere: the drafts go to a GitHub issue for review.

Card numbers are re-read from today's database for the session's month (same code as the live cards), so an
edited session file cannot put numbers on a card; differences from what was shown live are noted.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from nps import config
from nps.content import annotate, brand, card_themes, cards, checks, edits, glossary
from nps.content.transcript import Segment, fmt_time

MAX_ENTITY_SLIDES = 18  # Instagram carousels take up to 20 images: title + 18 + closing
INSTAGRAM_CAPTION_LIMIT = 2200
THREADS_LIMIT = 500
_NUM_FIELDS = ("status", "w_prev", "w", "flow_cr", "dq_pct")


@dataclass
class PostsResult:
    folder: Path
    images: list[Path]
    notes: list[str] = field(default_factory=list)


@dataclass
class _Named:
    i: int
    kind: str
    name: str
    first_t: float
    context_fund: str | None  # scheme key of the fund being discussed when this holding was first named
    live_cards: list[dict] = field(default_factory=list)


def _signature(card: dict | None) -> list:
    return sorted((m.get("fund"), m.get("holding"), *(m.get(k) for k in _NUM_FIELDS)) for m in annotate.card_moves(card))


def _collect(session: dict, idx: annotate.EntityIndex, notes: list[str]) -> list[_Named]:
    named: dict[int, _Named] = {}
    missing: set[str] = set()
    context: str | None = None
    for u in session["utterances"]:
        hits = u.get("entities") or []
        # Funds named in a sentence set the context for holdings in the same sentence.
        for h in sorted(hits, key=lambda h: h.get("kind") != "fund"):
            i = idx.find(h.get("kind"), h.get("name"), h.get("key"))
            if i is None:
                if h.get("kind") != "topic":
                    missing.add(h.get("name"))
                continue
            e = idx.entities[i]
            if e.kind == "fund":
                context = e.key
            n = named.get(i)
            if n is None:
                n = named[i] = _Named(i, e.kind, e.name, float(u["t_seconds"]), context if e.kind == "stock" else e.key)
            if h.get("card") is not None:
                n.live_cards.append(h["card"])
    for name in sorted(missing):
        notes.append(f"'{name}' was named in the session but is not in the database for {session['month']}: no card made.")
    return sorted(named.values(), key=lambda n: n.first_t)


def _pick_rows(rows: list[dict], context: str | None, session_funds: set[str]) -> tuple[dict, list[dict], str]:
    """Which fund's row is the headline for a holding: the fund being discussed, else a fund named in the session
    with the biggest ₹ move, else the biggest ₹ move in the category. Rows arrive biggest move first."""
    if context:
        for r in rows:
            if r["scheme_key"] == context:
                basis = "the fund being discussed when it was named"
                break
        else:
            r = None
    else:
        r = None
    if r is None:
        r = next((x for x in rows if x["scheme_key"] in session_funds), None)
        basis = "a fund named in the session (biggest ₹ move)" if r else "biggest ₹ move in the category"
        r = r or rows[0]
    rest = [x for x in rows if x is not r]
    others = [x for x in rest if x["scheme_key"] in session_funds] + [x for x in rest if x["scheme_key"] not in session_funds]
    return r, others[:3], basis


def _choose(slides: list[dict]) -> tuple[list[dict], list[str]]:
    """Too many for one carousel: keep every fund, then the holdings with the biggest ₹ move on their headline row;
    the result stays in the order things were first named."""
    order = {id(s): k for k, s in enumerate(slides)}
    funds = [s for s in slides if s["kind"] == "fund"][:MAX_ENTITY_SLIDES]
    holdings = sorted((s for s in slides if s["kind"] == "holding"),
                      key=lambda s: (-abs(s["primary"].get("flow_cr") or 0), order[id(s)]))
    keep = funds + holdings[:MAX_ENTITY_SLIDES - len(funds)]
    kept = {id(s) for s in keep}
    return sorted(keep, key=lambda s: order[id(s)]), [s["entity"] for s in slides if id(s) not in kept]


def _facts_md(slides: list[dict], month: date) -> str:
    out = [f"# Facts for these posts: {month:%B %Y}", "",
           "From each fund's public monthly portfolio disclosure, via the local database. These are the only numbers "
           "the posts may use, written exactly as here.", "",
           "Status: NEW = bought for the first time, EXIT = sold completely, ADD / TRIM = units up / down by 5% or more, "
           "HOLD = units roughly unchanged, REENTRY = bought back after an exit. ₹ bought (+) / sold (−) is valued at "
           "the month-end price.", ""]
    head = ("| Fund | Holding | Status | % of fund before | % of fund now | ₹ cr bought(+)/sold(−) | Change in units |\n"
            "|---|---|---|---:|---:|---:|---:|")

    def row(r):
        f = lambda x, s="", dp=2: "–" if x is None else f"{x:,.{dp}f}{s}"
        shown = f" (card shows: {r['display']})" if r.get("display") else ""
        return (f"| {r['fund']} | {r['holding']}{shown} | {r['status']} | {f(r['w_prev'], '%')} | {f(r['w'], '%')} | "
                f"{f(r['flow_cr'], dp=1)} | {f(r['dq_pct'], '%', 1)} |")

    for s in slides:
        if s["kind"] == "fund":
            c = s["card"]
            was = f" (was ₹{c['aum_prev_cr']:,} cr in {cards.month_label(c.get('prev_month'))})" if c.get("aum_prev_cr") is not None else ""
            shown = f" (card shows: {s['display']})" if s.get("display") else ""
            out += [f"## Slide {s['page']}: {c['fund']}{shown}", f"Assets managed: ₹{c['aum_cr']:,} cr{was}", "",
                    "Biggest moves:", "", head, *(row(r) for r in c.get("moves") or []), ""]
        else:
            shown = f" (card shows: {s['display']})" if s.get("display") else ""
            out += [f"## Slide {s['page']}: {s['entity']}{shown}", "", head, row({**s["primary"], "display": s.get("display")}), *(row(r) for r in s["others"]), ""]
    return "\n".join(out)


POSTS_SYSTEM = """You write social-media post drafts for the YouTube channel "{channel}", which reviews what Indian mutual fund managers bought and sold each month, from the funds' public monthly portfolio disclosures. Audience: Indian retail investors, beginners to experienced. English, plain and specific.

You receive: FACTS (exact numbers from the disclosures, one section per card image), the list of CARD IMAGES already made, CHAPTER CANDIDATES (times where a fund or holding is first named) and the SESSION (what the speaker said, with times).

Hard rules
1. Numbers: use only numbers that appear in FACTS, written exactly as there (same decimals, same units). Never compute new figures (no differences, totals, ratios or re-rounding). Numbers the speaker says in the SESSION are not facts: do not use them. If a point needs a number that is not in FACTS, make it without a number.
2. Compliance: the channel is NOT registered with SEBI as an investment adviser or research analyst. Describe what funds did; never tell anyone to buy, sell, hold or switch, never call a fund or stock good or bad to own, no predictions, no price targets.
3. Flag judgement: every sentence in the SESSION that judges a named fund or fund manager, or reads as advice, goes under "Compliance flags" (time, what was said, why it is a risk, a neutral rewording). Never repeat such statements in the posts.
4. Chapters: YouTube chapters for the recording, from CHAPTER CANDIDATES and SESSION times only (m:ss). First chapter at 0:00, in order, at least 10 seconds apart, each naming the fund and the move or theme discussed there.
5. Instagram caption: at most {ig} characters, describes the carousel in order, ends with the line "Educational only, not investment advice." and then at most 5 hashtags. Threads post: at most {th} characters, a conversation starter that ends with a question.
6. No emojis except at most one per post. No clickbait the facts don't support.

Write a file named posts.md in the same folder as this prompt, exactly in this shape:

# Posts: <session title>

## Instagram caption
<caption>

## Threads post
<post>

## YouTube chapters
0:00 <title>
<m:ss> <title>
...

## Compliance flags
- <m:ss> "<what was said>". Risk: <why>. Neutral: <rewording>
(or "None.")
"""


def build_prompt(session: dict, facts_md: str, slides: list[dict], images: list[Path], named: list[_Named],
                 card_title: str | None = None) -> str:
    corrections = glossary.Glossary.load().corrections
    timeline = []
    for u in session["utterances"]:
        text = glossary.correct([Segment(0, u["text"])], corrections)[0][0].text
        names = ", ".join(sorted({h["name"] for h in u.get("entities") or [] if h.get("kind") != "topic"}))
        timeline.append(f"[{fmt_time(u['t_seconds'])}] {text}" + (f"   (named: {names})" if names else ""))
    seen_funds: list[str] = []
    candidates = []
    for n in named:
        if n.kind == "fund" and n.name not in seen_funds:
            seen_funds.append(n.name)
            candidates.append(f"- {fmt_time(n.first_t)} {n.name} (fund) first named")
        elif n.kind == "stock":
            candidates.append(f"- {fmt_time(n.first_t)} {n.name} first named")
    return "\n".join([
        "Paste everything below this line into Claude, or follow it yourself. Save the result as posts.md in this "
        "folder, then run:  nps annotate check <this folder>",
        "-----",
        POSTS_SYSTEM.format(channel=brand.load().channel_name, ig=f"{INSTAGRAM_CAPTION_LIMIT:,}", th=THREADS_LIMIT),
        "-----",
        "SESSION DETAILS",
        f"- title: {session['title']}",
        *([f"- title on the first card: {card_title}"] if card_title and card_title != session["title"] else []),
        f"- data month: {date.fromisoformat(session['month'] + '-01'):%B %Y}",
        f"- session id: {session['id']}",
        "",
        "FACTS (exact numbers; use only these)",
        facts_md,
        "",
        "CARD IMAGES (already made, in carousel order)",
        *(f"- {p.name}" + (f": {s['entity']}" if s else "") for p, s in zip(images, [None] + slides + [None])),
        "",
        "CHAPTER CANDIDATES",
        *(candidates or ["- (none)"]),
        "",
        "SESSION",
        *timeline,
    ])


@dataclass
class Plan:
    """What the cards of one session say, independent of their style and size, with your edits applied."""
    session: dict
    month: date
    category: str | None
    funds_named: list[str]
    slides: list[dict]   # pages 2..N-1; each has page, key, kind, entity, label, the card data it draws, display name
    notes: list[str]
    named: list[_Named]
    candidates: list[dict] = field(default_factory=list)  # every card the session could have (with numbers)
    default_keys: list[str] = field(default_factory=list)  # the automatic choice
    edits: edits.Edits = field(default_factory=edits.Edits)

    @property
    def pages(self) -> int:
        return len(self.slides) + 2

    @property
    def title(self) -> str:
        return self.edits.title or self.session["title"]

    def files(self, ext: str = "png") -> list[str]:
        return ([f"01-title.{ext}"] + [f"{s['page']:02d}-{s['label']}.{ext}" for s in self.slides]
                + [f"{self.pages:02d}-closing.{ext}"])

    def describe(self) -> list[dict]:
        """Page list for the website: page number, what is on it."""
        out = [{"page": 1, "kind": "title", "key": "title", "entity": self.title}]
        out += [{"page": s["page"], "kind": s["kind"], "key": s["key"], "entity": s.get("display") or s["entity"],
                 "status": (s.get("primary") or {}).get("status")} for s in self.slides]
        return out + [{"page": self.pages, "kind": "closing", "key": "closing", "entity": "Disclaimer"}]

    def facts_text(self) -> str:
        """Every number any card of this session could show (for checking typed text)."""
        tmp = [{**c["slide"], "page": k} for k, c in enumerate(self.candidates, start=2)]
        return _facts_md(tmp, self.month) + "\n" + self.session["title"]

    def editor(self) -> dict:
        """What the card editor on the website needs."""
        chosen = {s["key"]: s for s in self.slides}
        return {
            "edits": self.edits.model_dump(mode="json"),
            "defaults": {"title": self.session["title"], "subtitle": cards.default_subtitle(self.month.isoformat()),
                         "cta": cards.DEFAULT_CTA, "closing_text": cards.DEFAULT_CLOSING},
            "default_keys": self.default_keys, "max_cards": edits.MAX_CARDS,
            "candidates": [{
                "key": c["key"], "kind": c["kind"], "entity": c["entity"], "first_named": c["slide"]["first_named"],
                "included": c["key"] in chosen, "display": (chosen.get(c["key"]) or {}).get("display"),
                "headline_fund": (chosen.get(c["key"], c["slide"]).get("primary") or {}).get("scheme_key"),
                "others": [r["scheme_key"] for r in chosen.get(c["key"], c["slide"]).get("others", [])],
                "funds": [{"scheme_key": r["scheme_key"], "fund": r["fund"], "status": r["status"]} for r in c["rows"]],
            } for c in self.candidates],
        }


def _others(rows: list[dict], primary: dict, session_funds: set[str]) -> list[dict]:
    rest = [x for x in rows if x is not primary]
    return ([x for x in rest if x["scheme_key"] in session_funds] + [x for x in rest if x["scheme_key"] not in session_funds])[:3]


def plan_posts(session_path: Path, db=None, edit: "edits.Edits | None" = None) -> Plan:
    """The cards of a session. Edits come from content/edits/<id>.json unless given (the website previews unsaved
    edits by passing them)."""
    from nps.db import get_db

    db = db or get_db()
    session = annotate.load_session(session_path)
    month = annotate.parse_month(session["month"])
    category = session.get("category")
    idx = annotate.entity_index(db, month, category)
    notes: list[str] = []
    named = _collect(session, idx, notes)
    session_funds = {idx.entities[n.i].key for n in named if n.kind == "fund"}

    slides: list[dict] = []
    candidates: list[dict] = []
    changed = 0
    for n in named:
        card = idx.cards[n.i]
        if n.live_cards and any(_signature(c) != _signature(card) for c in n.live_cards):
            changed += 1
        aliases = sorted(idx.entities[n.i].aliases)
        if n.kind == "fund":
            if card.get("no_data"):
                notes.append(f"{n.name}: no portfolio loaded for {month:%B %Y}; no card made.")
                continue
            sl = {"kind": "fund", "key": f"fund:{card['scheme_key']}", "entity": n.name,
                  "first_named": fmt_time(n.first_t), "card": card}
            rows = []
        elif n.kind == "stock":
            if not card["rows"]:
                notes.append(f"{n.name}: not held by any fund in scope in {month:%B %Y} or the month before; no card made.")
                continue
            primary, others, basis = _pick_rows(card["rows"], n.context_fund, session_funds)
            sl = {"kind": "holding", "key": f"holding:{n.name}", "entity": n.name, "first_named": fmt_time(n.first_t),
                  "primary": primary, "others": others, "headline_fund_chosen_because": basis}
            rows = card["rows"]
        else:
            continue
        slides.append(sl)
        candidates.append({"key": sl["key"], "kind": sl["kind"], "entity": n.name, "aliases": aliases, "rows": rows,
                           "slide": sl})
    if changed:
        notes.append(f"{changed} card(s) differ from what was shown live (the data was refreshed since); "
                     "the images use today's database.")
    if len(slides) > MAX_ENTITY_SLIDES:
        slides, dropped = _choose(slides)
        notes.append(f"{len(slides) + len(dropped)} funds/holdings have numbers; Instagram allows 20 images, so every "
                     f"fund and the holdings with the biggest ₹ moves got a card. No card: {', '.join(dropped)}.")
    default_keys = [sl["key"] for sl in slides]

    e = edits.load(session["id"]) if edit is None else edit
    by_key = {c["key"]: c for c in candidates}
    if e.slides is not None:
        keep = [k for k in e.slides if k in by_key]
        if len(keep) < len(e.slides):
            notes.append(f"{len(e.slides) - len(keep)} edited card(s) are no longer in this session and were skipped.")
        if keep:
            slides = [by_key[k]["slide"] for k in keep][:MAX_ENTITY_SLIDES]
            notes.append("Cards chosen and ordered by your edits.")
    out = []
    for sl in slides:
        sl = dict(sl)
        ce = e.cards.get(sl["key"])
        if ce:
            if ce.name:
                sl["display"] = ce.name
            if sl["kind"] == "holding":
                rows = by_key[sl["key"]]["rows"]
                if ce.fund:
                    sl["primary"] = next((r for r in rows if r["scheme_key"] == ce.fund), sl["primary"])
                    sl["headline_fund_chosen_because"] = "chosen in your edits"
                    sl["others"] = _others(rows, sl["primary"], session_funds)
                if ce.others is not None:
                    sl["others"] = [r for k in ce.others for r in rows if r["scheme_key"] == k and r is not sl["primary"]]
        out.append(sl)
    for k, sl in enumerate(out, start=2):
        sl["page"] = k
        sl["label"] = annotate.slug(sl["entity"])[:40]
    funds_named = [n.name for n in named if n.kind == "fund" and not idx.cards[n.i].get("no_data")]
    return Plan(session, month, category, funds_named, out, notes, named, candidates, default_keys, e)


def render_page(plan: Plan, page: int, style: str | None = None, size: str | None = None, brand_kit=None):
    """One card image (PIL) of the plan, in a style and size. page is 1-based."""
    th = card_themes.get(style or default_style())
    g = card_themes.SIZES[size or default_size()]
    b = brand_kit or brand.load()
    month_iso = plan.month.isoformat()
    e = plan.edits
    if page == 1:
        return cards.title_card(plan.title, month_iso, plan.category, plan.funds_named, 1, plan.pages, th, g, b,
                                subtitle=e.subtitle, cta=e.cta)
    if page == plan.pages:
        return cards.closing_card(glossary.Glossary.load().disclaimer, month_iso, plan.category, page, plan.pages, th, g, b,
                                  text=e.closing_text)
    if not 1 < page < plan.pages:
        raise IndexError(page)
    s = plan.slides[page - 2]
    if s["kind"] == "fund":
        return cards.fund_card(s["card"], plan.category, page, plan.pages, th, g, b, name=s.get("display"))
    return cards.move_card(s["primary"], s["others"], month_iso, plan.category, page, plan.pages, th, g, b,
                           name=s.get("display"))


IMAGE_FORMATS = {"png": ("PNG", {"optimize": True}), "jpg": ("JPEG", {"quality": 92, "optimize": True, "subsampling": 0})}


def save_image(im, path: Path, fmt: str = "png") -> Path:
    kind, opts = IMAGE_FORMATS[fmt]
    im.convert("RGB").save(path, kind, **opts)
    return path


def make_posts(session_path: Path, db=None, out_root: Path | None = None, style: str | None = None,
               fmt: str = "png", size: str | None = None) -> PostsResult:
    style = style or default_style()
    size = size or default_size()
    card_themes.get(style)  # unknown style or size: fail before writing anything
    if size not in card_themes.SIZES:
        raise KeyError(f"Unknown size '{size}'. Sizes: {', '.join(card_themes.SIZES)}")
    if fmt not in IMAGE_FORMATS:
        raise ValueError(f"format must be one of {', '.join(IMAGE_FORMATS)}")
    plan = plan_posts(session_path, db)
    session = plan.session
    folder = (out_root or config.POSTS_DIR) / session["id"]
    folder.mkdir(parents=True, exist_ok=True)
    for old in [*folder.glob("*.png"), *folder.glob("*.jpg")]:
        old.unlink()
    kit = brand.load()
    images = [save_image(render_page(plan, k, style, size, kit), folder / name, fmt)
              for k, name in enumerate(plan.files(fmt), start=1)]
    for sl in plan.slides:
        sl["file"] = plan.files(fmt)[sl["page"] - 1]
    facts_md = _facts_md(plan.slides, plan.month)
    (folder / "facts.md").write_text(facts_md + "\n", encoding="utf-8")
    (folder / "cards.json").write_text(json.dumps(
        {"session_id": session["id"], "title": session["title"], "month": session["month"], "category": plan.category,
         "style": style, "size": size, "format": fmt, "edited": not plan.edits.is_empty(), "images": [p.name for p in images], "slides": plan.slides, "notes": plan.notes},
        indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / "prompt_for_claude.md").write_text(build_prompt(session, facts_md, plan.slides, images, plan.named, plan.title) + "\n",
                                                 encoding="utf-8")
    return PostsResult(folder, images, plan.notes)


def style_examples(session_path: Path, out: Path, db=None) -> list[Path]:
    """docs/post-styles/<style>.jpg: the title, a fund, a holding and the closing card side by side, per style."""
    from PIL import Image

    plan = plan_posts(session_path, db)
    fund = next((s["page"] for s in plan.slides if s["kind"] == "fund"), 2)
    holding = next((s["page"] for s in plan.slides if s["kind"] == "holding" and s["primary"]["status"] in ("NEW", "ADD")),
                   next((s["page"] for s in plan.slides if s["kind"] == "holding"), 3))
    pages = [1, fund, holding, plan.pages]
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for sid in card_themes.THEMES:
        sheet = Image.new("RGB", (4 * 540 + 3 * 12, 675), "#FFFFFF")
        for k, p in enumerate(pages):
            sheet.paste(render_page(plan, p, sid).resize((540, 675), Image.Resampling.LANCZOS), (k * 552, 0))
        path = out / f"{sid}.jpg"
        sheet.save(path, "JPEG", quality=84, optimize=True, progressive=True)
        paths.append(path)
    return paths


STYLE_FILE = config.ROOT / "content" / "post_style.yaml"


def _style_settings() -> dict:
    import yaml

    try:
        return yaml.safe_load(STYLE_FILE.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, AttributeError):
        return {}


def default_style() -> str:
    """The style the morning routine and `nps annotate posts` use unless told otherwise (content/post_style.yaml)."""
    sid = str(_style_settings().get("default_style", "")).strip()
    return sid if sid in card_themes.THEMES else card_themes.DEFAULT_THEME


def default_size() -> str:
    sz = str(_style_settings().get("default_size", "")).strip()
    return sz if sz in card_themes.SIZES else "portrait"


def set_default_style(style_id: str, size: str | None = None) -> None:
    card_themes.get(style_id)
    size = size or default_size()
    if size not in card_themes.SIZES:
        raise KeyError(f"Unknown size '{size}'. Sizes: {', '.join(card_themes.SIZES)}")
    STYLE_FILE.write_text(
        "# Style and size of the post card images made by `nps annotate posts` and the morning routine.\n"
        "# Choose in the app (Content studio > Post styles) or write one of the styles: " + ", ".join(card_themes.THEMES) + "\n"
        "# and one of the sizes: " + ", ".join(card_themes.SIZES) + "\n"
        f"default_style: {style_id}\ndefault_size: {size}\n", encoding="utf-8")


def _section(md: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", md, re.M | re.S)
    return m.group(1).strip() if m else ""


def check_posts(folder: Path) -> dict:
    """Code checks on posts.md: numbers not in facts.md, chapters YouTube accepts, length limits. Writes checks.md."""
    posts = (folder / "posts.md").read_text(encoding="utf-8")
    facts_text = (folder / "facts.md").read_text(encoding="utf-8")
    meta = json.loads((folder / "cards.json").read_text(encoding="utf-8"))
    known = checks.known_numbers(facts_text)
    ig, th, ch = _section(posts, "Instagram caption"), _section(posts, "Threads post"), _section(posts, "YouTube chapters")
    untraced = checks.untraced_numbers("\n".join([ig, th]), known)
    rows = []
    for ln in ch.splitlines():
        m = re.match(r"^\s*(\d{1,2}:\d{2}(?::\d{2})?)\s+(.+)$", ln)
        if m:
            rows.append({"start": m.group(1), "title": m.group(2).strip()})
    session = annotate.load_session(config.SESSIONS_DIR / f"{meta['session_id']}.json") \
        if (config.SESSIONS_DIR / f"{meta['session_id']}.json").exists() else None
    duration = (max(u["t_seconds"] for u in session["utterances"]) + 5) if session else 24 * 3600
    _fixed, ch_notes = checks.fix_chapters(rows, duration)
    missing = [h for h in ("Instagram caption", "Threads post", "YouTube chapters", "Compliance flags") if f"## {h}" not in posts]
    result = {"untraced_numbers": untraced, "chapter_notes": ch_notes, "missing_sections": missing,
              "instagram_chars": len(ig), "threads_chars": len(th),
              "instagram_over": len(ig) > INSTAGRAM_CAPTION_LIMIT, "threads_over": len(th) > THREADS_LIMIT}
    ok = not (untraced or ch_notes or missing or result["instagram_over"] or result["threads_over"])
    result["ok"] = ok
    md = ["# Checks (by code)", "",
          "## Numbers not found in facts.md", *(f"- {n}" for n in untraced or ["None: every number traces to facts.md."]), "",
          "## Chapters", *(f"- {n}" for n in ch_notes or ["Valid for YouTube."]), "",
          "## Lengths",
          f"- Instagram caption: {len(ig):,} / {INSTAGRAM_CAPTION_LIMIT:,} characters" + (" — TOO LONG" if result["instagram_over"] else ""),
          f"- Threads post: {len(th)} / {THREADS_LIMIT} characters" + (" — TOO LONG" if result["threads_over"] else ""), ""]
    if missing:
        md += ["## Missing sections", *(f"- {h}" for h in missing), ""]
    (folder / "checks.md").write_text("\n".join(md), encoding="utf-8")
    return result
