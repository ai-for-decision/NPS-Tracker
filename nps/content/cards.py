"""Branded post cards (1080 x 1350, Instagram's portrait size) drawn with Pillow from card data, in any of the
styles in card_themes.py.

Every number on a card is printed from the card data as given (see nps.content.annotate for the shapes): no
arithmetic here except choosing the words "Bought"/"Sold" from the sign. Our own design, not screenshots of
other websites (operator's decision, DECISIONS.md 2026-11-30).

One layout for every style: the same grid, margins and order of information (what → in which fund → status →
% of fund before → now → ₹ bought/sold → change in units), so switching style never changes what a post says.
"""

from __future__ import annotations

from datetime import date

from PIL import Image

from nps import config
from nps.content import card_themes as themes
from nps.content.card_themes import H, W, Theme, draw_text, seeded, text_width

M = 72  # outer margin (also the safe zone: nothing important within 72 px of an edge)
TOP = 140  # content starts below the header
BOTTOM = H - 130  # content ends above the footer
STATUS = {k: (v, themes.DEEP[k]) for k, v in themes.STATUS_WORD.items()}  # kept for callers of the old module
CATEGORY_LABELS = {"Multi": "Multi asset", "Small": "Small cap", "Mid": "Mid cap", "Flexi": "Flexi cap",
                   "LM": "Large & mid cap", "Focused": "Focused", "Innovation": "Innovation"}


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


# --- text layout helpers ------------------------------------------------------------------------------------

def _wrap(face, size: int, text: str, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if text_width(face, size, trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _clip(face, size: int, text: str, max_w: int) -> str:
    if text_width(face, size, text) <= max_w:
        return text
    while text and text_width(face, size, text + "…") > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def _fit(face, text: str, max_w: int, max_lines: int, size: int, min_size: int) -> tuple[int, list[str]]:
    """Largest size (down to min_size) at which text wraps into max_lines; at min_size the last line is cut with …"""
    while True:
        lines = _wrap(face, size, text, max_w)
        if len(lines) <= max_lines or size <= min_size:
            break
        size -= 2
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _clip(face, size, lines[-1] + " …", max_w)
    return size, lines


def _shrink(face, text: str, size: int, max_w: int, min_size: int) -> int:
    while text_width(face, size, text) > max_w and size > min_size:
        size -= 2
    return size


class _Slide:
    """One card being drawn: the theme, its palette for this slide, and a seeded random source for textures."""

    def __init__(self, th: Theme, kind: str, key: str, tone: str | None = None):
        self.th, self.kind = th, kind
        self.pal = th.palette(kind, tone)
        self.rng = seeded(th.id, kind, key)
        im = Image.new("RGB", (W, H), self.pal.bg)
        im = th.background(im, self.pal, self.rng, kind)
        self.im = th.accent_mark(im.convert("RGB"), self.pal, self.rng)

    # drawing that goes through the theme
    def text(self, xy, s, face, size, fill):
        return draw_text(self.im, xy, s, face, size, fill)

    def label(self, xy, s, on_panel=False):
        th = self.th
        s = s.upper() if th.label_upper else s
        size = 24 if th.label_upper else 30
        self.text(xy, s, th.label, size, self.pal.panel_muted if on_panel else self.pal.muted)

    def lines(self, xy, lines, face, size, fill, gap=1.16, headline=False) -> int:
        x, y = xy
        for ln in lines:
            if headline:
                self.im = self.th.headline_fx(self.im.convert("RGB"), (x, y), ln, size, self.pal, self.rng).convert("RGB")
            else:
                self.text((x, y), ln, face, size, fill)
            y += int(size * gap)
        return y

    def panel(self, box):
        self.im = self.th.panel(self.im.convert("RGB"), box, self.pal, self.rng).convert("RGB")

    def rule(self, x0, y, x1, width=2):
        self.im = self.th.rule(self.im.convert("RGB"), x0, y, x1, self.pal, self.rng, width).convert("RGB")

    def badge(self, x, y, status, size) -> int:
        im, right = self.th.badge(self.im.convert("RGB"), x, y, status, size, self.rng)
        self.im = im.convert("RGB")
        return right

    def frame(self, month_iso: str, category: str | None, page: int, pages: int):
        th, p = self.th, self.pal
        right = " · ".join(x for x in (date.fromisoformat(month_iso).strftime("%B %Y"),
                                       CATEGORY_LABELS.get(category or "", category or "")) if x)
        rw = text_width(themes.INTER, 26, right)
        self.text((W - M - rw, 46), right, themes.INTER, 26, p.muted)
        room, name, size = int(W - 2 * M - rw - 40), config.CHANNEL_NAME.upper(), 26
        while size > 18 and text_width(themes.INTER_B, size, name) > room:
            size -= 1
        self.text((M, 46 + (26 - size) // 2), _clip(themes.INTER_B, size, name, room), themes.INTER_B, size, p.accent)
        self.rule(M, 98, W - M)
        self.rule(M, H - 118, W - M)
        self.text((M, H - 96), f"Source: each fund's public monthly portfolio disclosure, {month_label(month_iso)}.",
                  themes.INTER, 23, p.muted)
        self.text((M, H - 62), "Educational only. Not investment advice.", themes.INTER, 23, p.muted)
        pg = f"{page} / {pages}"
        self.text((W - M - text_width(themes.INTER, 23, pg), H - 62), pg, themes.INTER, 23, p.muted)

    def done(self) -> Image.Image:
        return self.th.finish(self.im, self.rng)


def _theme(th: Theme | str | None) -> Theme:
    return th if isinstance(th, Theme) else themes.get(th)


# --- slides ---------------------------------------------------------------------------------------------------

def title_card(title: str, month_iso: str, category: str | None, funds: list[str], page: int, pages: int,
               theme: Theme | str | None = None) -> Image.Image:
    th = _theme(theme)
    s = _Slide(th, "title", title)
    p = s.pal
    y = 230
    s.label((M, y), "Monthly portfolio review")
    size, lines = _fit(th.head, title, W - 2 * M, 4, 96, 56)
    y = s.lines((M, y + 52), lines, th.head, size, p.ink, 1.12, headline=True) + 30
    sub = "What fund managers bought and sold in " + date.fromisoformat(month_iso).strftime("%B %Y")
    sz, l2 = _fit(th.body, sub, W - 2 * M, 3, 44, 32)
    y = s.lines((M, y), l2, th.body, sz, p.muted) + 50
    if funds:
        s.label((M, y), "Funds in this episode")
        y += 52
        for name in funds[:5]:
            s.text((M, y), "•  " + _clip(th.body, 36, name, W - 2 * M - 40), th.body, 36, p.ink)
            y += 54
        if len(funds) > 5:
            s.text((M, y), f"…and {len(funds) - 5} more", th.body, 36, p.muted)
    swipe = "Swipe  →"
    s.text((W - M - text_width(themes.INTER_B, 40, swipe), H - 200), swipe, themes.INTER_B, 40, p.accent)
    s.frame(month_iso, category, page, pages)
    return s.done()


def move_card(primary: dict, others: list[dict], month_iso: str, category: str | None, page: int, pages: int,
              theme: Theme | str | None = None) -> Image.Image:
    """One holding in one fund: status, % of fund before → now, ₹ bought/sold, change in units; up to 3 other funds."""
    th = _theme(theme)
    s = _Slide(th, "move", f"{primary['fund']}|{primary['holding']}", primary.get("status"))
    p = s.pal
    y = TOP
    s.label((M, y), "Holding")
    size, lines = _fit(th.head, primary["holding"], W - 2 * M, 3, 76, 44)
    y = s.lines((M, y + 42), lines, th.head, size, p.ink, 1.1, headline=True) + 8
    for ln in _wrap(th.body, 34, "in " + primary["fund"], W - 2 * M)[:2]:
        s.text((M, y), ln, th.body, 34, p.muted)
        y += 46
    y += 16
    s.badge(M, y, primary["status"], 32)
    y += 92

    # Big panel: % of fund before -> now (the headline number)
    s.panel((M, y, W - M, y + 230))
    s.label((M + 40, y + 30), "% of the fund", on_panel=True)
    big = f"{before_pct(primary)}  →  {pct(primary['w'])}"
    bs = _shrink(th.num, big, 92, W - 2 * M - 80, 50)
    s.text((M + 40, y + 76), big, th.num, bs, p.panel_ink)
    when = f"{month_label(primary.get('prev_month')) or 'previous month'}  →  {month_label(primary.get('month') or month_iso)}"
    s.text((M + 40, y + 182), when, themes.INTER, 26, p.panel_muted)
    y += 262

    # Two tiles: rupees bought/sold, change in units
    tw = (W - 2 * M - 30) // 2
    verb, amount = flow_words(primary.get("flow_cr"))
    tiles = [(f"{verb} at month-end price", amount, ""),
             ("Change in units", units(primary.get("dq_pct")),
              "" if primary.get("dq_pct") is not None else "not shown for a new buy or full exit")]
    for k, (lab, val, note) in enumerate(tiles):
        x = M + k * (tw + 30)
        s.panel((x, y, x + tw, y + 170))
        s.text((x + 32, y + 26), _clip(themes.INTER_B, 24, lab, tw - 64), themes.INTER_B, 24, p.panel_muted)
        vs = _shrink(th.num, val, 60, tw - 64, 36)
        s.text((x + 32, y + 64), val, th.num, vs, p.panel_ink)
        if note:
            s.text((x + 32, y + 136), _clip(themes.INTER, 20, note, tw - 64), themes.INTER, 20, p.panel_muted)
    y += 206

    if others:
        s.label((M, y), "Other funds discussed")
        _rows(s, y + 58, others[:3], show_fund=True)
    s.frame(month_iso, category, page, pages)
    return s.done()


def _rows(s: _Slide, y: int, rows: list[dict], show_fund: bool, bottom: int = BOTTOM - 10) -> int:
    """Two lines per row: name and ₹ bought/sold; then the status badge and % of fund before -> now.
    Stops before `bottom` rather than overlapping the footer."""
    th, p = s.th, s.pal
    for r in rows:
        if y + 100 > bottom:
            break
        s.rule(M, y - 14, W - M, 1)
        cr = signed_cr(r.get("flow_cr"))
        crw = text_width(th.num, 30, cr)
        name = r["fund"] if show_fund else r["holding"]
        s.text((M, y), _clip(themes.INTER_B, 30, name, int(W - 2 * M - crw - 30)), themes.INTER_B, 30, p.ink)
        s.text((W - M - crw, y), cr, th.num, 30, p.ink)
        y += 48
        x = s.badge(M, y, r["status"], 20)
        s.text((x + 24, y + 3), f"{before_pct(r)} → {pct(r['w'])} of the fund", themes.INTER, 26, p.muted)
        y += 62
    return y


def fund_card(card: dict, category: str | None, page: int, pages: int, theme: Theme | str | None = None) -> Image.Image:
    """A fund: AUM now and before, and its biggest stock/ETF/REIT moves."""
    th = _theme(theme)
    month_iso = card["month"]
    s = _Slide(th, "fund", card["fund"])
    p = s.pal
    y = TOP
    s.label((M, y), "Fund")
    size, lines = _fit(th.head, card["fund"], W - 2 * M, 3, 76, 44)
    y = s.lines((M, y + 42), lines, th.head, size, p.ink, 1.1, headline=True) + 24
    s.panel((M, y, W - M, y + 164))
    s.label((M + 40, y + 28), f"Assets managed, {month_label(month_iso)}", on_panel=True)
    s.text((M + 40, y + 70), f"₹{card['aum_cr']:,} cr", th.num, 64, p.panel_ink)
    if card.get("aum_prev_cr") is not None:
        was = f"was ₹{card['aum_prev_cr']:,} cr in {month_label(card.get('prev_month'))}"
        s.text((W - M - 40 - text_width(themes.INTER, 28, was), y + 100), was, themes.INTER, 28, p.panel_muted)
    y += 206
    moves = card.get("moves") or []
    s.label((M, y), "Biggest moves (₹ bought + / sold − at month-end price)")
    y += 58
    if not moves:
        s.text((M, y), "No buys or sells in stocks, ETFs or REITs this month.", th.body, 30, p.muted)
    else:
        _rows(s, y, moves[:5], show_fund=False)
    s.frame(month_iso, category, page, pages)
    return s.done()


def closing_card(disclaimer: str, month_iso: str, category: str | None, page: int, pages: int,
                 theme: Theme | str | None = None) -> Image.Image:
    th = _theme(theme)
    s = _Slide(th, "closing", "closing")
    p = s.pal
    y = 200
    size, lines = _fit(th.head, config.CHANNEL_NAME, W - 2 * M, 3, 64, 40)
    y = s.lines((M, y), lines, th.head, size, p.accent, 1.12) + 30
    y = s.lines((M, y), _wrap(th.body, 36, "Full monthly review on the channel. Every number here is from the funds' "
                                         "own monthly portfolio disclosures.", W - 2 * M), th.body, 36, p.ink) + 40
    s.rule(M, y, W - M)
    y += 40
    s.label((M, y), "Disclaimer")
    ds, dl = _fit(themes.INTER, disclaimer, W - 2 * M, 12, 32, 22)
    s.lines((M, y + 52), dl, themes.INTER, ds, p.muted, 1.3)
    s.frame(month_iso, category, page, pages)
    return s.done()
