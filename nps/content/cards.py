"""Branded post cards (1080 x 1350, Instagram's portrait size) drawn with Pillow from card data, in any of the
styles in card_themes.py.

Every number on a card is printed from the card data as given (see nps.content.annotate for the shapes): no
arithmetic here except choosing the words "Bought"/"Sold" from the sign. Our own design, not screenshots of
other websites (operator's decision, DECISIONS.md 2026-11-30).

One layout for every style: the same grid, margins and order of information (what → in which fund → status →
% of fund before → now → ₹ bought/sold → change in units), so switching style never changes what a post says.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from PIL import Image

from nps.content import card_themes as themes
from nps.content.brand import Brand
from nps.content.card_themes import W, Geo, Theme, draw_text, seeded, text_width

M = 72  # outer margin (also the safe zone: nothing important within 72 px of an edge)
TOP = 140  # content starts below the header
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
    """One card being drawn: the theme, its palette for this slide, the canvas geometry, the brand kit, and a seeded
    random source for textures. Layout code uses y measured from the top of the content block (0..hb); this class
    adds the block's offset, so a story (9:16) is the same card with free space above and below."""

    def __init__(self, th: Theme, kind: str, key: str, tone: str | None = None, g: Geo | None = None,
                 brand: Brand | None = None):
        self.th, self.kind = th, kind
        self.g = g or themes.PORTRAIT
        self.brand = brand or Brand()
        pal = th.palette(kind, tone)
        if self.brand.accent:  # the brand colour, lightened or darkened only as much as this background needs
            pal = replace(pal, accent=themes.readable(self.brand.accent, pal.bg))
        self.pal = pal
        self.rng = seeded(th.id, kind, key, self.g.name)
        self.oy, self.hb = self.g.oy, self.g.hb
        im = Image.new("RGB", (self.g.w, self.g.h), self.pal.bg)
        im = th.background(im, self.pal, self.rng, kind, self.g)
        self.im = th.accent_mark(im.convert("RGB"), self.pal, self.rng, self.g)

    @property
    def compact(self) -> bool:
        return self.g.compact

    def _y(self, xy):
        return (xy[0], xy[1] + self.oy)

    # drawing that goes through the theme
    def text(self, xy, s, face, size, fill):
        return draw_text(self.im, self._y(xy), s, face, size, fill)

    def label(self, xy, s, on_panel=False, fx=False):
        th = self.th
        s = s.upper() if th.label_upper else s
        size = 24 if th.label_upper else 30
        if fx:
            x, y = self._y(xy)
            self.im = th.label_fx(self.im, (x, y, x + text_width(th.label, size, s), y + size), self.rng).convert("RGB")
        self.text(xy, s, th.label, size, self.pal.panel_muted if on_panel else self.pal.muted)

    def lines(self, xy, lines, face, size, fill, gap=1.16, headline=False) -> int:
        x, y = xy
        for ln in lines:
            if headline:
                self.im = self.th.headline_fx(self.im.convert("RGB"), self._y((x, y)), ln, size, self.pal, self.rng).convert("RGB")
            else:
                self.text((x, y), ln, face, size, fill)
            y += int(size * gap)
        return y

    def panel(self, box):
        x0, y0, x1, y1 = box
        self.im = self.th.panel(self.im.convert("RGB"), (x0, y0 + self.oy, x1, y1 + self.oy), self.pal, self.rng).convert("RGB")

    def rule(self, x0, y, x1, width=2):
        self.im = self.th.rule(self.im.convert("RGB"), x0, y + self.oy, x1, self.pal, self.rng, width).convert("RGB")

    def badge(self, x, y, status, size) -> int:
        im, right = self.th.badge(self.im.convert("RGB"), x, y + self.oy, status, size, self.rng)
        self.im = im.convert("RGB")
        return right

    def frame(self, month_iso: str, category: str | None, page: int, pages: int):
        p, b, hb = self.pal, self.brand, self.hb
        right = " · ".join(x for x in (date.fromisoformat(month_iso).strftime("%B %Y"),
                                       CATEGORY_LABELS.get(category or "", category or "")) if x)
        rw = text_width(themes.INTER, 26, right)
        self.text((W - M - rw, 46), right, themes.INTER, 26, p.muted)
        x = M
        if b.logo is not None:  # logo, 44 px tall, left of the channel name
            lg = b.logo.copy()
            lg.thumbnail((132, 44), Image.Resampling.LANCZOS)
            self.im.paste(lg, (M, 36 + (44 - lg.height) // 2 + self.oy), lg)
            x = M + lg.width + 14
        room, name, size = int(W - x - M - rw - 40), b.channel_name.upper(), 26
        while size > 18 and text_width(themes.INTER_B, size, name) > room:
            size -= 1
        self.text((x, 46 + (26 - size) // 2), _clip(themes.INTER_B, size, name, room), themes.INTER_B, size, p.accent)
        self.rule(M, 98, W - M)
        self.rule(M, hb - 118, W - M)
        self.text((M, hb - 96), f"Source: each fund's public monthly portfolio disclosure, {month_label(month_iso)}.",
                  themes.INTER, 23, p.muted)
        self.text((M, hb - 62), "Educational only. Not investment advice.", themes.INTER, 23, p.muted)
        pg = f"{b.handle}  ·  {page} / {pages}" if b.handle else f"{page} / {pages}"
        self.text((W - M - text_width(themes.INTER, 23, pg), hb - 62), pg, themes.INTER, 23, p.muted)

    def done(self) -> Image.Image:
        return self.th.finish(self.im, self.rng)


def _theme(th: Theme | str | None) -> Theme:
    return th if isinstance(th, Theme) else themes.get(th)


def _geo(g: Geo | str | None) -> Geo:
    if g is None:
        return themes.PORTRAIT
    return g if isinstance(g, Geo) else themes.SIZES[g]


DEFAULT_CTA = "Swipe  →"


def default_subtitle(month_iso: str) -> str:
    return "What fund managers bought and sold in " + date.fromisoformat(month_iso).strftime("%B %Y")


DEFAULT_CLOSING = "Full monthly review on the channel. Every number here is from the funds' own monthly portfolio disclosures."


# --- slides ---------------------------------------------------------------------------------------------------

def title_card(title: str, month_iso: str, category: str | None, funds: list[str], page: int, pages: int,
               theme: Theme | str | None = None, size: Geo | str | None = None, brand: Brand | None = None,
               subtitle: str | None = None, cta: str | None = None) -> Image.Image:
    th = _theme(theme)
    s = _Slide(th, "title", title, g=_geo(size), brand=brand)
    p, c = s.pal, s.compact
    y = 180 if c else 230
    s.label((M, y), "Monthly portfolio review", fx=True)
    size_, lines = _fit(th.head, title, W - 2 * M, 3 if c else 4, 84 if c else 96, 52)
    y = s.lines((M, y + 52), lines, th.head, size_, p.ink, 1.12, headline=True) + 30
    sz, l2 = _fit(th.body, subtitle or default_subtitle(month_iso), W - 2 * M, 2 if c else 3, 40 if c else 44, 30)
    y = s.lines((M, y), l2, th.body, sz, p.muted) + (36 if c else 50)
    cta_y = s.hb - 200
    if funds and y + 52 + 54 < cta_y - 10:
        s.label((M, y), "Funds in this episode")
        y += 52
        room = max(0, int((cta_y - 10 - y) // 54))
        shown = funds[:min(5, room)]
        if len(funds) > len(shown) and shown:
            shown = shown[:-1] if len(shown) == room else shown
        for name in shown:
            s.text((M, y), "•  " + _clip(th.body, 36, name, W - 2 * M - 40), th.body, 36, p.ink)
            y += 54
        if len(funds) > len(shown):
            s.text((M, y), f"…and {len(funds) - len(shown)} more", th.body, 36, p.muted)
    cta = DEFAULT_CTA if cta is None else cta
    if cta:
        s.text((W - M - text_width(themes.INTER_B, 40, cta), cta_y), cta, themes.INTER_B, 40, p.accent)
    s.frame(month_iso, category, page, pages)
    return s.done()


def move_card(primary: dict, others: list[dict], month_iso: str, category: str | None, page: int, pages: int,
              theme: Theme | str | None = None, size: Geo | str | None = None, brand: Brand | None = None,
              name: str | None = None) -> Image.Image:
    """One holding in one fund: status, % of fund before → now, ₹ bought/sold, change in units; other funds below
    while they fit. `name` is an optional display name for the holding (the numbers never change)."""
    th = _theme(theme)
    s = _Slide(th, "move", f"{primary['fund']}|{primary['holding']}", primary.get("status"), g=_geo(size), brand=brand)
    p, c = s.pal, s.compact
    y = TOP
    s.label((M, y), "Holding")
    size_, lines = _fit(th.head, name or primary["holding"], W - 2 * M, 2 if c else 3, 68 if c else 76, 44)
    y = s.lines((M, y + 42), lines, th.head, size_, p.ink, 1.1, headline=True) + 8
    for ln in _wrap(th.body, 34, "in " + primary["fund"], W - 2 * M)[:1 if c else 2]:
        s.text((M, y), _clip(th.body, 34, ln, W - 2 * M), th.body, 34, p.muted)
        y += 46
    y += 12 if c else 16
    s.badge(M, y, primary["status"], 30 if c else 32)
    y += 84 if c else 92

    ph = 196 if c else 230
    s.panel((M, y, W - M, y + ph))
    s.label((M + 40, y + 28), "% of the fund", on_panel=True)
    big = f"{before_pct(primary)}  →  {pct(primary['w'])}"
    bs = _shrink(th.num, big, 80 if c else 92, W - 2 * M - 80, 50)
    s.text((M + 40, y + 70), big, th.num, bs, p.panel_ink)
    when = f"{month_label(primary.get('prev_month')) or 'previous month'}  →  {month_label(primary.get('month') or month_iso)}"
    s.text((M + 40, y + ph - 48), when, themes.INTER, 26, p.panel_muted)
    y += ph + (24 if c else 32)

    tw, th_ = (W - 2 * M - 30) // 2, (148 if c else 170)
    verb, amount = flow_words(primary.get("flow_cr"))
    tiles = [(f"{verb} at month-end price", amount, ""),
             ("Change in units", units(primary.get("dq_pct")),
              "" if primary.get("dq_pct") is not None else "not shown for a new buy or full exit")]
    for k, (lab, val, note) in enumerate(tiles):
        x = M + k * (tw + 30)
        s.panel((x, y, x + tw, y + th_))
        s.text((x + 32, y + 24), _clip(themes.INTER_B, 24, lab, tw - 64), themes.INTER_B, 24, p.panel_muted)
        vs = _shrink(th.num, val, 56 if c else 60, tw - 64, 36)
        s.text((x + 32, y + 60), val, th.num, vs, p.panel_ink)
        if note:
            s.text((x + 32, y + th_ - 34), _clip(themes.INTER, 20, note, tw - 64), themes.INTER, 20, p.panel_muted)
    y += th_ + 36

    if others and y + 58 + 100 <= s.hb - 140:
        s.label((M, y), "Other funds discussed")
        _rows(s, y + 58, others[:3], show_fund=True)
    s.frame(month_iso, category, page, pages)
    return s.done()


def _rows(s: _Slide, y: int, rows: list[dict], show_fund: bool, bottom: int | None = None) -> int:
    """Two lines per row: name and ₹ bought/sold; then the status badge and % of fund before -> now.
    Stops before `bottom` rather than overlapping the footer."""
    th, p = s.th, s.pal
    bottom = (s.hb - 140) if bottom is None else bottom
    for r in rows:
        if y + 100 > bottom:
            break
        s.rule(M, y - 14, W - M, 1)
        cr = signed_cr(r.get("flow_cr"))
        crw = text_width(th.num, 30, cr)
        label = r["fund"] if show_fund else r.get("display") or r["holding"]
        s.text((M, y), _clip(themes.INTER_B, 30, label, int(W - 2 * M - crw - 30)), themes.INTER_B, 30, p.ink)
        s.text((W - M - crw, y), cr, th.num, 30, p.ink)
        y += 48
        x = s.badge(M, y, r["status"], 20)
        s.text((x + 24, y + 3), f"{before_pct(r)} → {pct(r['w'])} of the fund", themes.INTER, 26, p.muted)
        y += 62
    return y


def fund_card(card: dict, category: str | None, page: int, pages: int, theme: Theme | str | None = None,
              size: Geo | str | None = None, brand: Brand | None = None, name: str | None = None) -> Image.Image:
    """A fund: AUM now and before, and its biggest stock/ETF/REIT moves (as many as fit)."""
    th = _theme(theme)
    month_iso = card["month"]
    s = _Slide(th, "fund", card["fund"], g=_geo(size), brand=brand)
    p, c = s.pal, s.compact
    y = TOP
    s.label((M, y), "Fund")
    size_, lines = _fit(th.head, name or card["fund"], W - 2 * M, 2 if c else 3, 68 if c else 76, 44)
    y = s.lines((M, y + 42), lines, th.head, size_, p.ink, 1.1, headline=True) + 24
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
                 theme: Theme | str | None = None, size: Geo | str | None = None, brand: Brand | None = None,
                 text: str | None = None) -> Image.Image:
    th = _theme(theme)
    s = _Slide(th, "closing", "closing", g=_geo(size), brand=brand)
    p, c, b = s.pal, s.compact, s.brand
    y = 150 if c else 200
    size_, lines = _fit(th.head, b.channel_name, W - 2 * M, 2 if c else 3, 60 if c else 64, 40)
    y = s.lines((M, y), lines, th.head, size_, p.accent, 1.12) + (14 if b.handle else 30)
    if b.handle:
        y = s.lines((M, y), [f"Follow {b.handle}"], themes.INTER_B, 34, p.ink) + 24
    y = s.lines((M, y), _wrap(th.body, 34 if c else 36, text or DEFAULT_CLOSING, W - 2 * M)[:4], th.body,
                34 if c else 36, p.ink) + (28 if c else 40)
    s.rule(M, y, W - M)
    y += 32 if c else 40
    s.label((M, y), "Disclaimer")
    room = s.hb - 140 - (y + 52)
    ds, dl = _fit(themes.INTER, disclaimer, W - 2 * M, 12, 32, 20)
    while len(dl) * ds * 1.3 > room and ds > 18:  # shrink to fit the space left, never cut the disclaimer
        ds -= 1
        dl = _wrap(themes.INTER, ds, disclaimer, W - 2 * M)
    s.lines((M, y + 52), dl, themes.INTER, ds, p.muted, 1.3)
    s.frame(month_iso, category, page, pages)
    return s.done()
