"""Branded post cards (1080 x 1350 PNG, Instagram's portrait size) drawn with Pillow from card data.

Every number on a card is printed from the card data as given (see nps.content.annotate for the shapes): no
arithmetic here except choosing the words "Bought"/"Sold" from the sign. Our own design, not screenshots of
other websites (operator's decision, DECISIONS.md 2026-11-30).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from nps import config

W, H = 1080, 1350
M = 72  # outer margin
FONT_DIR = Path(__file__).parent / "fonts"

BG = "#0E1726"
PANEL = "#16223A"
LINE = "#2A3A5A"
TEXT = "#F4F6FA"
MUTED = "#9AA7BD"
ACCENT = "#F2B705"

STATUS = {  # label shown on the badge, colour
    "NEW": ("NEW BUY", "#22A861"),
    "ADD": ("ADDED", "#1F9E8F"),
    "TRIM": ("TRIMMED", "#D9820B"),
    "EXIT": ("FULL EXIT", "#DC3B3B"),
    "HOLD": ("HELD", "#5B6B85"),
    "REENTRY": ("BOUGHT BACK", "#3A74D9"),
    "NA": ("FIRST MONTH", "#5B6B85"),
}
CATEGORY_LABELS = {"Multi": "Multi asset", "Small": "Small cap", "Mid": "Mid cap", "Flexi": "Flexi cap",
                   "LM": "Large & mid cap", "Focused": "Focused", "Innovation": "Innovation"}


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / ("Inter-Bold.otf" if bold else "Inter-Regular.otf")), size)


def _wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if d.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _fit(d, text: str, max_w: int, max_lines: int, size: int, min_size: int, bold: bool = False):
    """Largest font (down to min_size) at which text wraps into max_lines; at min_size the last line is cut with …"""
    while True:
        f = _font(size, bold)
        lines = _wrap(d, text, f, max_w)
        if len(lines) <= max_lines or size <= min_size:
            break
        size -= 2
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and d.textlength(lines[-1] + "…", font=f) > max_w:
            lines[-1] = lines[-1][:-1].rstrip()
        lines[-1] += "…"
    return f, lines


def _text_block(d, xy, lines, font, fill, gap=1.18) -> int:
    x, y = xy
    step = int(font.size * gap)
    for ln in lines:
        d.text((x, y), ln, font=font, fill=fill)
        y += step
    return y


def _one_line(d, text: str, font, max_w: int) -> str:
    if d.textlength(text, font=font) <= max_w:
        return text
    while text and d.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


# --- number wording (values printed exactly as given) --------------------------------------------------------

def pct(x) -> str:
    return "–" if x is None else f"{x:.2f}%"


def before_pct(row: dict) -> str:
    if row.get("w_prev") is None:
        return "not held" if row.get("status") in ("NEW", "REENTRY") else "–"
    return pct(row["w_prev"])


def flow_words(x) -> tuple[str, str]:
    """('Bought', '₹55.2 cr') from +55.2; ('Sold', '₹14.0 cr') from -14.0."""
    if x is None:
        return "Bought / sold", "–"
    return ("Sold" if x < 0 else "Bought"), f"₹{abs(x):,.1f} cr"


def signed_cr(x) -> str:
    return "–" if x is None else ("−" if x < 0 else "+") + f"₹{abs(x):,.1f} cr"


def units(x) -> str:
    return "–" if x is None else f"{x:+.1f}%"


def month_label(iso: str | None) -> str:
    return "" if not iso else date.fromisoformat(iso).strftime("%b %Y")


# --- frame ----------------------------------------------------------------------------------------------------

def _frame(month_iso: str, category: str | None, page: int, pages: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 10], fill=ACCENT)
    right = " · ".join(x for x in (date.fromisoformat(month_iso).strftime("%B %Y"), CATEGORY_LABELS.get(category or "", category or "")) if x)
    fr = _font(26)
    rw = d.textlength(right, font=fr)
    d.text((W - M - rw, 46), right, font=fr, fill=MUTED)
    room, name, size = int(W - 2 * M - rw - 40), config.CHANNEL_NAME.upper(), 26
    while size > 18 and d.textlength(name, font=_font(size, True)) > room:
        size -= 1
    f = _font(size, True)
    d.text((M, 46 + (26 - size) // 2), _one_line(d, name, f, room), font=f, fill=ACCENT)
    d.line([M, 98, W - M, 98], fill=LINE, width=2)
    d.line([M, H - 118, W - M, H - 118], fill=LINE, width=2)
    fs = _font(23)
    d.text((M, H - 96), f"Source: each fund's public monthly portfolio disclosure, {month_label(month_iso)}.", font=fs, fill=MUTED)
    d.text((M, H - 62), "Educational only. Not investment advice.", font=fs, fill=MUTED)
    pg = f"{page} / {pages}"
    d.text((W - M - d.textlength(pg, font=fs), H - 62), pg, font=fs, fill=MUTED)
    return im, d


def _badge(d, x: int, y: int, status: str, size: int = 30) -> int:
    label, colour = STATUS.get(status, (status, "#5B6B85"))
    f = _font(size, True)
    w = int(d.textlength(label, font=f)) + size
    h = int(size * 1.7)
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=colour)
    d.text((x + size // 2, y + (h - size) // 2 - 3), label, font=f, fill="#FFFFFF")
    return x + w


def _label(d, xy, text):
    d.text(xy, text.upper(), font=_font(24, True), fill=MUTED)


# --- slides ---------------------------------------------------------------------------------------------------

def title_card(title: str, month_iso: str, category: str | None, funds: list[str], page: int, pages: int) -> Image.Image:
    im, d = _frame(month_iso, category, page, pages)
    y = 230
    _label(d, (M, y), "Monthly portfolio review")
    f, lines = _fit(d, title, W - 2 * M, 4, 96, 56, bold=True)
    y = _text_block(d, (M, y + 50), lines, f, TEXT, 1.12) + 30
    sub = "What fund managers bought and sold in " + date.fromisoformat(month_iso).strftime("%B %Y")
    f2, l2 = _fit(d, sub, W - 2 * M, 3, 44, 32)
    y = _text_block(d, (M, y), l2, f2, MUTED) + 50
    if funds:
        _label(d, (M, y), "Funds in this episode")
        y += 48
        fr = _font(36)
        for name in funds[:5]:
            d.text((M, y), "•  " + _one_line(d, name, fr, W - 2 * M - 40), font=fr, fill=TEXT)
            y += 52
        if len(funds) > 5:
            d.text((M, y), f"…and {len(funds) - 5} more", font=fr, fill=MUTED)
    fb = _font(40, True)
    d.text((W - M - d.textlength("Swipe  →", font=fb), H - 200), "Swipe  →", font=fb, fill=ACCENT)
    return im


def move_card(primary: dict, others: list[dict], month_iso: str, category: str | None, page: int, pages: int) -> Image.Image:
    """One holding in one fund: status, % of fund before → now, ₹ bought/sold, change in units; up to 3 other funds."""
    im, d = _frame(month_iso, category, page, pages)
    y = 140
    _label(d, (M, y), "Holding")
    f, lines = _fit(d, primary["holding"], W - 2 * M, 3, 76, 44, bold=True)
    y = _text_block(d, (M, y + 42), lines, f, TEXT, 1.1) + 8
    fi = _font(34)
    for ln in _wrap(d, "in " + primary["fund"], fi, W - 2 * M)[:2]:
        d.text((M, y), ln, font=fi, fill=MUTED)
        y += 44
    y += 18
    _badge(d, M, y, primary["status"], 32)
    y += 92

    # Big panel: % of fund before -> now
    d.rounded_rectangle([M, y, W - M, y + 230], radius=28, fill=PANEL)
    _label(d, (M + 40, y + 30), "% of the fund")
    big = f"{before_pct(primary)}  →  {pct(primary['w'])}"
    fb = _font(92, True)
    while d.textlength(big, font=fb) > W - 2 * M - 80 and fb.size > 50:
        fb = _font(fb.size - 4, True)
    d.text((M + 40, y + 74), big, font=fb, fill=TEXT)
    when = f"{month_label(primary.get('prev_month')) or 'previous month'}  →  {month_label(primary.get('month') or month_iso)}"
    d.text((M + 40, y + 180), when, font=_font(26), fill=MUTED)
    y += 260

    # Two tiles: rupees bought/sold, change in units
    tw = (W - 2 * M - 30) // 2
    verb, amount = flow_words(primary.get("flow_cr"))
    for k, (lab, val, note) in enumerate([
            (f"{verb} at month-end price", amount, ""),
            ("Change in units", units(primary.get("dq_pct")),
             "" if primary.get("dq_pct") is not None else "not shown for a new buy or full exit")]):
        x = M + k * (tw + 30)
        d.rounded_rectangle([x, y, x + tw, y + 170], radius=24, fill=PANEL)
        d.text((x + 32, y + 26), _one_line(d, lab, _font(24, True), tw - 64), font=_font(24, True), fill=MUTED)
        fv = _font(60, True)
        while d.textlength(val, font=fv) > tw - 64 and fv.size > 36:
            fv = _font(fv.size - 4, True)
        d.text((x + 32, y + 66), val, font=fv, fill=TEXT)
        if note:
            d.text((x + 32, y + 136), _one_line(d, note, _font(20), tw - 64), font=_font(20), fill=MUTED)
    y += 200

    if others:
        _label(d, (M, y), "Other funds discussed")
        _rows(d, y + 58, others[:3], show_fund=True)
    return im


def _rows(d, y: int, rows: list[dict], show_fund: bool, bottom: int = H - 140) -> int:
    """Two lines per row: name and ₹ bought/sold; then the status badge and % of fund before -> now.
    Stops before `bottom` rather than overlapping the footer."""
    fh = _font(30, True)
    for r in rows:
        if y + 96 > bottom:
            break
        d.line([M, y - 12, W - M, y - 12], fill=LINE, width=1)
        cr = signed_cr(r.get("flow_cr"))
        crw = d.textlength(cr, font=fh)
        d.text((M, y), _one_line(d, r["fund"] if show_fund else r["holding"], fh, int(W - 2 * M - crw - 30)), font=fh, fill=TEXT)
        d.text((W - M - crw, y), cr, font=fh, fill=TEXT)
        y += 46
        x = _badge(d, M, y, r["status"], 20)
        d.text((x + 24, y + 2), f"{before_pct(r)} → {pct(r['w'])} of the fund", font=_font(26), fill=MUTED)
        y += 60
    return y


def fund_card(card: dict, category: str | None, page: int, pages: int) -> Image.Image:
    """A fund: AUM now and before, and its biggest stock/ETF/REIT moves."""
    month_iso = card["month"]
    im, d = _frame(month_iso, category, page, pages)
    y = 140
    _label(d, (M, y), "Fund")
    f, lines = _fit(d, card["fund"], W - 2 * M, 3, 76, 44, bold=True)
    y = _text_block(d, (M, y + 42), lines, f, TEXT, 1.1) + 24
    d.rounded_rectangle([M, y, W - M, y + 160], radius=28, fill=PANEL)
    _label(d, (M + 40, y + 28), f"Assets managed, {month_label(month_iso)}")
    aum = f"₹{card['aum_cr']:,} cr"
    d.text((M + 40, y + 68), aum, font=_font(64, True), fill=TEXT)
    if card.get("aum_prev_cr") is not None:
        was = f"was ₹{card['aum_prev_cr']:,} cr in {month_label(card.get('prev_month'))}"
        d.text((W - M - 40 - d.textlength(was, font=_font(28)), y + 98), was, font=_font(28), fill=MUTED)
    y += 200
    moves = card.get("moves") or []
    _label(d, (M, y), "Biggest moves (₹ bought + / sold − at month-end price)")
    y += 50
    if not moves:
        d.text((M, y), "No buys or sells in stocks, ETFs or REITs this month.", font=_font(30), fill=MUTED)
        return im
    _rows(d, y, moves[:5], show_fund=False)
    return im


def closing_card(disclaimer: str, month_iso: str, category: str | None, page: int, pages: int) -> Image.Image:
    im, d = _frame(month_iso, category, page, pages)
    y = 200
    f, lines = _fit(d, config.CHANNEL_NAME, W - 2 * M, 3, 64, 40, bold=True)
    y = _text_block(d, (M, y), lines, f, ACCENT, 1.12) + 30
    fr = _font(36)
    y = _text_block(d, (M, y), _wrap(d, "Full monthly review on the channel. Every number here is from the funds' "
                                     "own monthly portfolio disclosures.", fr, W - 2 * M), fr, TEXT) + 40
    d.line([M, y, W - M, y], fill=LINE, width=2)
    y += 40
    _label(d, (M, y), "Disclaimer")
    fd, dl = _fit(d, disclaimer, W - 2 * M, 12, 32, 22)
    _text_block(d, (M, y + 48), dl, fd, MUTED, 1.3)
    return im
