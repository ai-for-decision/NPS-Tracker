"""Visual styles for the post cards. Every style draws the SAME layout and information (see cards.py); a style only
chooses colours, typefaces and "materials" (pencil strokes, marker, watercolour, ink grain...).

Design rules every style keeps (checked in tests/test_card_styles.py):
- Numbers are always set in Inter with tabular digits, never in a handwriting font: hand-drawn digits read as
  approximate, and these are exact figures from fund disclosures.
- Text contrast meets WCAG AA (4.5:1) against the surface it sits on, badges included.
- Status is never colour alone: every badge says it in words (NEW BUY, FULL EXIT...).
- Textures are seeded from the slide's content, so re-rendering gives the identical image.
"""

from __future__ import annotations

import math
import random
import zlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import features, Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1350
FONT_DIR = Path(__file__).parent / "fonts"

# Badge fills with white text: every one is at least 4.5:1 against white.
DEEP = {"NEW": "#1A7F4B", "ADD": "#0F766E", "TRIM": "#A15C00", "EXIT": "#B42318", "HOLD": "#4B5563",
        "REENTRY": "#1D4ED8", "NA": "#4B5563"}
STATUS_WORD = {"NEW": "NEW BUY", "ADD": "ADDED", "TRIM": "TRIMMED", "EXIT": "FULL EXIT", "HOLD": "HELD",
               "REENTRY": "BOUGHT BACK", "NA": "FIRST MONTH"}


# --- colour helpers -------------------------------------------------------------------------------------------

def rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def rgba(h: str, a: int) -> tuple[int, int, int, int]:
    return (*rgb(h), a)


def luminance(h: str | tuple) -> float:
    c = rgb(h) if isinstance(h, str) else h[:3]
    lin = [(v / 255) / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a: str, b: str, t: float) -> str:
    """t=0 -> a, t=1 -> b."""
    x, y = rgb(a), rgb(b)
    return "#" + "".join(f"{round(x[i] + (y[i] - x[i]) * t):02X}" for i in range(3))


def readable(colour: str, bg: str, ratio: float = 4.5) -> str:
    """The same hue, lightened (on dark backgrounds) or darkened (on light ones) just enough to reach `ratio`."""
    if contrast(colour, bg) >= ratio:
        return colour
    target = "#FFFFFF" if luminance(bg) < 0.18 else "#000000"
    for k in range(1, 21):
        c = mix(colour, target, k / 20)
        if contrast(c, bg) >= ratio:
            return c
    return target


def seeded(*parts) -> random.Random:
    return random.Random(zlib.crc32(":".join(str(p) for p in parts).encode("utf-8")))


# --- fonts and text with glyph fallback ----------------------------------------------------------------------

@lru_cache(maxsize=256)
def font(file: str, size: int, variation: str | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT_DIR / file), size)
    if variation:
        f.set_variation_by_name(variation)
    return f


@lru_cache(maxsize=4096)
def has_glyph(file: str, variation: str | None, ch: str) -> bool:
    if ch.isspace():
        return True
    f = font(file, 40, variation)
    m, nd = f.getmask(ch), f.getmask("￿")
    return not (m.size == nd.size and bytes(m) == bytes(nd))


@dataclass(frozen=True)
class Face:
    file: str
    variation: str | None = None
    numeric: bool = False  # tabular digits

    def at(self, size: int) -> ImageFont.FreeTypeFont:
        return font(self.file, size, self.variation)

    def fallback(self) -> "Face":
        bold = "Bold" in self.file or (self.variation or "") in ("Bold", "Black", "SemiBold") or "Marker" in self.file \
            or "Brush" in self.file
        return Face("Inter-Bold.otf" if bold else "Inter-Regular.otf", None, self.numeric)


INTER = Face("Inter-Regular.otf")
INTER_B = Face("Inter-Bold.otf")
NUM = Face("Inter-Bold.otf", numeric=True)


def _runs(face: Face, s: str):
    out, cur, cur_face = [], "", None
    for ch in s:
        f = face if has_glyph(face.file, face.variation, ch) else face.fallback()
        if f != cur_face and cur:
            out.append((cur_face, cur))
            cur = ""
        cur_face = f
        cur += ch
    if cur:
        out.append((cur_face, cur))
    return out


# Fixed-width digits need Pillow's libraqm, which some Macs lack. Without it the digits are only spaced a little differently.
TABULAR = ["tnum"] if features.check("raqm") else None


def text_width(face: Face, size: int, s: str) -> float:
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    feats = TABULAR if face.numeric else None
    return sum(d.textlength(t, font=f.at(size), features=feats) for f, t in _runs(face, s))


def draw_text(im: Image.Image, xy, s: str, face: Face, size: int, fill) -> float:
    """Draw s with its top-left at xy (the primary face's ascent sets the baseline). Returns the width."""
    d = ImageDraw.Draw(im, "RGBA")
    x, y = xy
    base = y + face.at(size).getmetrics()[0]
    feats = TABULAR if face.numeric else None
    x0 = x
    for f, t in _runs(face, s):
        d.text((x, base), t, font=f.at(size), fill=fill, anchor="ls", features=feats)
        x += d.textlength(t, font=f.at(size), features=feats)
    return x - x0


@dataclass(frozen=True)
class Geo:
    """Canvas size and where the card's content block sits on it. Portrait is the design size; a story keeps the
    same block with free space above and below (Instagram's own buttons cover those areas); square uses a shorter,
    compact block."""
    name: str
    label: str
    w: int
    h: int
    oy: int   # top of the content block
    hb: int   # height of the content block

    @property
    def compact(self) -> bool:
        return self.hb < 1300

    def zones(self) -> list[tuple[float, float, float, float]]:
        """Strips free of text on every card (under the header rule, the side margins, and for a story the space
        above and below the block). Sparkles, confetti and lights go only here."""
        o, b = self.oy, self.oy + self.hb
        z = [(0, o + 104, self.w, o + 132), (0, o + 104, 56, b - 126), (self.w - 56, o + 104, self.w, b - 126)]
        if o > 40:
            z += [(0, 0, self.w, o - 20), (0, b + 20, self.w, self.h)]
        return z


SIZES = {"portrait": Geo("portrait", "Portrait 4:5 (feed)", 1080, 1350, 0, 1350),
         "square": Geo("square", "Square 1:1", 1080, 1080, 0, 1080),
         "story": Geo("story", "Story / Reel 9:16", 1080, 1920, 285, 1350)}
PORTRAIT = SIZES["portrait"]


def zone_point(rng: random.Random, g: Geo = PORTRAIT) -> tuple[float, float]:
    zones = g.zones()
    areas = [(x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in zones]
    x0, y0, x1, y1 = rng.choices(zones, weights=areas)[0]
    return rng.uniform(x0, x1), rng.uniform(y0, y1)


# --- drawing primitives ----------------------------------------------------------------------------------------

@lru_cache(maxsize=16)
def _noise_tile(seed: int, amp: int, size: int = 192) -> Image.Image:
    r = random.Random(seed)
    data = bytes(max(0, min(255, int(128 + r.gauss(0, amp)))) for _ in range(size * size))
    return Image.frombytes("L", (size, size), data)


def grain(im: Image.Image, seed: int, amp: int = 9, blur: float = 0.0) -> Image.Image:
    """Add paper / print grain (deterministic). im: RGB."""
    tile = _noise_tile(seed, amp)
    if blur:
        tile = tile.filter(ImageFilter.GaussianBlur(blur))
    big = Image.new("L", im.size)
    for x in range(0, im.width, tile.width):
        for y in range(0, im.height, tile.height):
            big.paste(tile, (x, y))
    return ImageChops.add(im, Image.merge("RGB", (big, big, big)), scale=1.0, offset=-128)


def multiply(im: Image.Image, layer: Image.Image) -> Image.Image:
    """Multiply-blend an RGBA layer (transparent = no change) into an RGB(A) image, like ink on paper."""
    white = Image.new("RGBA", im.size, (255, 255, 255, 255))
    flat = Image.alpha_composite(white, layer).convert("RGB")
    out = ImageChops.multiply(im.convert("RGB"), flat)
    return out.convert(im.mode)


def _wobble(p0, p1, rng: random.Random, jitter: float, seg: float = 28.0):
    (x0, y0), (x1, y1) = p0, p1
    n = max(2, int(math.hypot(x1 - x0, y1 - y0) / seg))
    nx, ny = -(y1 - y0), (x1 - x0)
    ln = math.hypot(nx, ny) or 1
    nx, ny = nx / ln, ny / ln
    phase, freq = rng.uniform(0, 6.28), rng.uniform(0.6, 1.4)
    pts = []
    for i in range(n + 1):
        t = i / n
        off = math.sin(phase + t * 6.28 * freq) * jitter * 0.6 + rng.uniform(-jitter, jitter) * 0.4
        pts.append((x0 + (x1 - x0) * t + nx * off, y0 + (y1 - y0) * t + ny * off))
    return pts


def rough_line(im, p0, p1, rng, width=3, fill=(40, 40, 40, 200), jitter=2.0, passes=2, overshoot=6):
    d = ImageDraw.Draw(im, "RGBA")
    (x0, y0), (x1, y1) = p0, p1
    ln = math.hypot(x1 - x0, y1 - y0) or 1
    ux, uy = (x1 - x0) / ln, (y1 - y0) / ln
    for _ in range(passes):
        a = rng.uniform(-overshoot, overshoot * 0.3)
        b = rng.uniform(-overshoot * 0.3, overshoot)
        q0 = (x0 - ux * a + rng.uniform(-1.5, 1.5), y0 - uy * a + rng.uniform(-1.5, 1.5))
        q1 = (x1 + ux * b + rng.uniform(-1.5, 1.5), y1 + uy * b + rng.uniform(-1.5, 1.5))
        d.line(_wobble(q0, q1, rng, jitter), fill=fill, width=width, joint="curve")


def rough_rect(im, box, rng, width=3, fill=(40, 40, 40, 200), jitter=2.0, passes=2):
    x0, y0, x1, y1 = box
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        rough_line(im, a, b, rng, width, fill, jitter, passes)


def rough_ellipse(im, box, rng, width=3, fill=(40, 40, 40, 220), loops=1.15):
    x0, y0, x1, y1 = box
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    start = rng.uniform(0, 6.28)
    pts = []
    steps = 64
    for i in range(int(steps * loops) + 1):
        t = start + i / steps * 6.28
        k = 1 + 0.05 * math.sin(t * 3 + start) + rng.uniform(-0.015, 0.015) + 0.04 * (i / steps)
        pts.append((cx + math.cos(t) * rx * k, cy + math.sin(t) * ry * k))
    ImageDraw.Draw(im, "RGBA").line(pts, fill=fill, width=width, joint="curve")


def hatch(im, box, rng, fill=(60, 60, 60, 40), spacing=13, width=2, angle=-55, radius=0):
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = x1 - x0, y1 - y0
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    t = math.radians(angle)
    span = w + h
    for k in range(-span, span, spacing):
        j = rng.uniform(-2, 2)
        p0 = (k + j, 0)
        p1 = (k + j + math.cos(t) * span * 2, math.sin(t) * span * 2)
        d.line([(p0[0] - math.cos(t) * span, p0[1] - math.sin(t) * span), p1], fill=fill, width=width)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    a = ImageChops.multiply(layer.getchannel("A"), mask)
    layer.putalpha(a)
    im.paste(layer, (x0, y0), layer)


def _deform(poly, rng, depth, var):
    for _ in range(depth):
        out = []
        for i in range(len(poly)):
            (ax, ay), (bx, by) = poly[i], poly[(i + 1) % len(poly)]
            ln = math.hypot(bx - ax, by - ay)
            mx, my = (ax + bx) / 2 + rng.gauss(0, ln * var), (ay + by) / 2 + rng.gauss(0, ln * var)
            out += [(ax, ay), (mx, my)]
        poly = out
    return poly


def wash(im: Image.Image, box, colour: str, rng, layers=14, alpha=20, spread=0.12) -> Image.Image:
    """A watercolour wash filling roughly `box`, multiplied into the paper. Returns the new image."""
    x0, y0, x1, y1 = box
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    base = [(cx + math.cos(a) * rx * 1.02, cy + math.sin(a) * ry * 1.02)
            for a in [i / 10 * 6.283 for i in range(10)]]
    # a superellipse-ish base so panels stay roughly rectangular
    base = [(cx + (abs(math.cos(a)) ** 0.35) * math.copysign(1, math.cos(a)) * rx,
             cy + (abs(math.sin(a)) ** 0.35) * math.copysign(1, math.sin(a)) * ry)
            for a in [i / 16 * 6.283 for i in range(16)]]
    base = _deform(base, rng, 2, spread * 0.5)
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    col = rgb(colour)
    for _ in range(layers):
        poly = _deform(base, rng, 3, spread * 0.35)
        d.polygon(poly, fill=(*col, alpha))
    edge = _deform(base, rng, 3, spread * 0.25)
    d.line(edge + [edge[0]], fill=(*col, alpha * 3), width=3)
    layer = layer.filter(ImageFilter.GaussianBlur(1.6))
    return multiply(im, layer)


def highlighter(im: Image.Image, box, colour: str, rng, alpha=200) -> Image.Image:
    x0, y0, x1, y1 = box
    sk = rng.uniform(-6, 6)
    poly = [(x0 + rng.uniform(-6, 4), y0 + sk + rng.uniform(-3, 3)), (x1 + rng.uniform(-4, 8), y0 - sk + rng.uniform(-3, 3)),
            (x1 + rng.uniform(-8, 4), y1 - sk + rng.uniform(-3, 3)), (x0 + rng.uniform(-4, 6), y1 + sk + rng.uniform(-3, 3))]
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer, "RGBA").polygon(poly, fill=rgba(colour, alpha))
    return multiply(im, layer.filter(ImageFilter.GaussianBlur(0.8)))


def halftone(im: Image.Image, box, colour: str, spacing=12, r=2.6, angle=15, offset=(0, 0)) -> Image.Image:
    x0, y0, x1, y1 = box
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    t = math.radians(angle)
    c = rgba(colour, 255)
    for i in range(-40, int((x1 - x0) / spacing) + 40):
        for j in range(-40, int((y1 - y0) / spacing) + 40):
            gx, gy = i * spacing, j * spacing
            x = x0 + gx * math.cos(t) - gy * math.sin(t) + offset[0]
            y = y0 + gx * math.sin(t) + gy * math.cos(t) + offset[1]
            if x0 <= x <= x1 and y0 <= y <= y1:
                d.ellipse([x - r, y - r, x + r, y + r], fill=c)
    return multiply(im, layer)


def gradient(stops: list[list[str]], size: tuple[int, int] = (W, H)) -> Image.Image:
    """Smooth mesh gradient from a small grid of colours."""
    rows, cols = len(stops), len(stops[0])
    small = Image.new("RGB", (cols, rows))
    for j, row in enumerate(stops):
        for i, c in enumerate(row):
            small.putpixel((i, j), rgb(c))
    return small.resize(size, Image.Resampling.BICUBIC)


# --- themes ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Palette:
    bg: str        # main background colour (for contrast checks; textured styles approximate it)
    ink: str       # text on the background
    muted: str     # secondary text on the background
    accent: str
    line: str
    panel: str     # panel surface (approximate for textured panels)
    panel_ink: str
    panel_muted: str


class Theme:
    id = "midnight"
    name = "Midnight"
    description = "Dark navy with a gold accent. Calm, premium, easy on the eyes at night."
    best_for = "Default. Works for every post; strong on dark-mode feeds."
    head: Face = INTER_B
    label: Face = INTER_B
    body: Face = INTER
    num: Face = NUM
    label_upper = True
    radius = 28
    pal = Palette(bg="#0E1726", ink="#F4F6FA", muted="#A9B4C7", accent="#F2B705", line="#2A3A5A",
                  panel="#16223A", panel_ink="#F4F6FA", panel_muted="#A9B4C7")
    badge_fill = DEEP
    badge_text = "#FFFFFF"

    def palette(self, kind: str, tone: str | None) -> Palette:
        return self.pal

    def swatches(self) -> list[str]:
        p = self.pal
        return [p.bg, p.panel, p.accent, p.ink]

    # surfaces
    def background(self, im: Image.Image, pal: Palette, rng: random.Random, kind: str, g: Geo = PORTRAIT) -> Image.Image:
        return im

    def accent_mark(self, im: Image.Image, pal: Palette, rng, g: Geo = PORTRAIT) -> Image.Image:
        ImageDraw.Draw(im).rectangle([0, 0, g.w, 10], fill=pal.accent)
        return im

    def panel(self, im: Image.Image, box, pal: Palette, rng) -> Image.Image:
        ImageDraw.Draw(im, "RGBA").rounded_rectangle(box, radius=self.radius, fill=pal.panel)
        return im

    def rule(self, im: Image.Image, x0, y, x1, pal: Palette, rng, width=2) -> Image.Image:
        ImageDraw.Draw(im, "RGBA").line([x0, y, x1, y], fill=pal.line, width=width)
        return im

    def badge(self, im: Image.Image, x, y, status: str, size: int, rng) -> tuple[Image.Image, int]:
        word = STATUS_WORD.get(status, status)
        w = int(text_width(self.label, size, word)) + size
        h = int(size * 1.7)
        ImageDraw.Draw(im, "RGBA").rounded_rectangle([x, y, x + w, y + h], radius=h // 2,
                                                     fill=self.badge_fill.get(status, DEEP["HOLD"]))
        draw_text(im, (x + size // 2, y + (h - size) // 2 - int(size * 0.12)), word, self.label, size, self.badge_text)
        return im, x + w

    def label_fx(self, im: Image.Image, box, rng) -> Image.Image:
        """Hook to decorate the title card's top label (Marker draws a highlighter swipe)."""
        return im

    def headline_fx(self, im: Image.Image, xy, s: str, size: int, pal: Palette, rng) -> Image.Image:
        """Draw a headline line (hook for styles that add a shadow or highlight)."""
        draw_text(im, xy, s, self.head, size, pal.ink)
        return im

    def finish(self, im: Image.Image, rng) -> Image.Image:
        return im.convert("RGB")

    def contrast_pairs(self) -> list[tuple[str, str, str]]:
        out = []
        for kind, tone in self.sample_tones():
            p = self.palette(kind, tone)
            out += [(f"{kind}/{tone} ink on background", p.ink, p.bg), (f"{kind}/{tone} muted on background", p.muted, p.bg),
                    (f"{kind}/{tone} accent text on background", p.accent, p.bg),
                    (f"{kind}/{tone} ink on panel", p.panel_ink, p.panel), (f"{kind}/{tone} muted on panel", p.panel_muted, p.panel)]
        for s, c in self.badge_fill.items():
            out.append((f"badge {s}", self.badge_text_for(s), c))
        return out

    def badge_text_for(self, status: str) -> str:
        return self.badge_text

    def sample_tones(self):
        return [("move", None)]


class Newsprint(Theme):
    id = "newsprint"
    name = "Newsprint"
    description = "Cream paper, black ink, a serif headline and newspaper rules. Feels like a research note."
    best_for = "Serious explainers and month-end summaries; builds trust."
    head = Face("Fraunces-Variable.ttf", "Black")
    pal = Palette(bg="#F4EFE4", ink="#1C1A17", muted="#5C554A", accent="#A4161A", line="#1C1A17",
                  panel="#ECE5D5", panel_ink="#1C1A17", panel_muted="#5C554A")
    radius = 0

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        return im

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, g.w, 12], fill=pal.ink)
        d.rectangle([0, 16, g.w, 18], fill=pal.ink)
        return im

    def panel(self, im, box, pal, rng):
        x0, y0, x1, y1 = box
        d = ImageDraw.Draw(im)
        d.rectangle(box, fill=pal.panel)
        d.line([x0, y0, x1, y0], fill=pal.ink, width=4)
        d.line([x0, y0 + 8, x1, y0 + 8], fill=pal.ink, width=1)
        d.line([x0, y1, x1, y1], fill=pal.ink, width=2)
        return im

    def badge(self, im, x, y, status, size, rng):
        word = STATUS_WORD.get(status, status)
        w = int(text_width(self.label, size, word)) + size
        h = int(size * 1.6)
        ImageDraw.Draw(im).rectangle([x, y, x + w, y + h], fill=self.badge_fill.get(status, DEEP["HOLD"]))
        draw_text(im, (x + size // 2, y + (h - size) // 2 - int(size * 0.12)), word, self.label, size, "#FFFFFF")
        return im, x + w

    def finish(self, im, rng):
        return grain(im.convert("RGB"), rng.randint(0, 9), amp=7)


class Pencil(Theme):
    id = "pencil"
    name = "Pencil sketch"
    description = "Graphite on sketchbook paper: hand-drawn boxes, hatching and circled labels. Numbers stay crisp."
    best_for = "Teaching posts and 'what changed' stories; feels personal and approachable."
    head = Face("Kalam-Bold.ttf")
    label = Face("Kalam-Bold.ttf")
    body = Face("Kalam-Regular.ttf")
    label_upper = False
    graphite = (46, 46, 46)
    pal = Palette(bg="#F5F3EE", ink="#2B2B2B", muted="#595959", accent="#2B2B2B", line="#2B2B2B",
                  panel="#ECEAE4", panel_ink="#2B2B2B", panel_muted="#545454")

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        d = ImageDraw.Draw(im, "RGBA")
        for y in range(150 % 54, g.h, 54):  # faint sketchbook lines
            d.line([0, y, g.w, y], fill=(120, 140, 170, 22), width=1)
        return im

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        rough_line(im, (40, 26), (g.w - 40, 22), rng, width=4, fill=(*self.graphite, 150), jitter=2.5, passes=3)
        return im

    def panel(self, im, box, pal, rng):
        hatch(im, box, rng, fill=(*self.graphite, 26), spacing=12, width=2)
        rough_rect(im, box, rng, width=3, fill=(*self.graphite, 190), jitter=2.2, passes=2)
        return im

    def rule(self, im, x0, y, x1, pal, rng, width=2):
        rough_line(im, (x0, y), (x1, y), rng, width=2, fill=(*self.graphite, 120), jitter=1.5, passes=1, overshoot=3)
        return im

    def badge(self, im, x, y, status, size, rng):
        word = STATUS_WORD.get(status, status).title()
        f = Face("Kalam-Bold.ttf")
        tw = text_width(f, int(size * 1.15), word)
        colour = self.badge_fill.get(status, DEEP["HOLD"])
        h = int(size * 1.7)
        draw_text(im, (x + size * 0.7, y + h * 0.5 - size * 0.75), word, f, int(size * 1.15), colour)
        rough_ellipse(im, (x, y - 4, x + tw + size * 1.4, y + h + 4), rng, width=3, fill=rgba(colour, 230))
        return im, int(x + tw + size * 1.4)

    def badge_text_for(self, status):
        return self.pal.bg  # the label is the coloured text itself, on paper

    def contrast_pairs(self):
        out = [p for p in super().contrast_pairs() if not p[0].startswith("badge")]
        return out + [(f"badge {s}", c, self.pal.bg) for s, c in self.badge_fill.items()]

    def finish(self, im, rng):
        return grain(im.convert("RGB"), rng.randint(0, 9), amp=10, blur=0.6)


class Marker(Theme):
    id = "marker"
    name = "Marker board"
    description = "Thick black marker on a whiteboard with highlighter swipes for each status. Energetic and sketchy."
    best_for = "Hooks and Reels covers; the boldest of the hand-drawn looks."
    head = Face("PermanentMarker-Regular.ttf")
    label = INTER_B
    pal = Palette(bg="#FBFBF7", ink="#161616", muted="#4D4D4D", accent="#161616", line="#161616",
                  panel="#FBFBF7", panel_ink="#161616", panel_muted="#4D4D4D")
    hi = {"NEW": "#8EF0A8", "ADD": "#8FE3D5", "TRIM": "#FFD08A", "EXIT": "#FF9C9C", "HOLD": "#DADADA",
          "REENTRY": "#A9C8FF", "NA": "#DADADA"}
    badge_fill = hi
    badge_text = "#161616"

    def swatches(self):
        return ["#FBFBF7", "#161616", "#FFE14D", "#8EF0A8", "#FF9C9C"]

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        return im

    def panel(self, im, box, pal, rng):
        rough_rect(im, box, rng, width=6, fill=(22, 22, 22, 235), jitter=2.6, passes=1)
        return im

    def rule(self, im, x0, y, x1, pal, rng, width=2):
        rough_line(im, (x0, y), (x1, y), rng, width=3, fill=(22, 22, 22, 200), jitter=1.8, passes=1, overshoot=4)
        return im

    def badge(self, im, x, y, status, size, rng):
        word = STATUS_WORD.get(status, status)
        f = Face("PermanentMarker-Regular.ttf")
        tw = text_width(f, int(size * 1.05), word)
        h = int(size * 1.7)
        im = highlighter(im, (x, y + 2, x + tw + size, y + h - 2), self.hi.get(status, "#DADADA"), rng)
        draw_text(im, (x + size / 2, y + (h - size) / 2 - size * 0.25), word, f, int(size * 1.05), "#161616")
        return im, int(x + tw + size)

    def headline_fx(self, im, xy, s, size, pal, rng):
        draw_text(im, xy, s, self.head, size, pal.ink)
        return im

    def label_fx(self, im, box, rng):
        x0, y0, x1, y1 = box
        return highlighter(im, (x0 - 12, y0 - 8, x1 + 14, y1 + 8), "#FFE14D", rng)

    def finish(self, im, rng):
        return grain(im.convert("RGB"), rng.randint(0, 9), amp=4)


class Watercolour(Theme):
    id = "watercolour"
    name = "Watercolour"
    description = "Soft painted washes on textured paper with a brush-lettered headline. Warm and human."
    best_for = "Long-term and 'calm investing' themes; stands out in a busy finance feed."
    head = Face("CaveatBrush-Regular.ttf")
    label_upper = True
    pal = Palette(bg="#FBF7EF", ink="#2D2A26", muted="#5E574F", accent="#B5452B", line="#C9BBA8",
                  panel="#DCE8F0", panel_ink="#2D2A26", panel_muted="#4F4A44")
    washes = ["#9CC5E3", "#F2B48C", "#B6D7A8", "#E8B4C8", "#F3D27A"]

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        im = wash(im, (-160, -180, 420, 260), "#F6C9A8", rng, layers=10, alpha=14, spread=0.2)
        im = wash(im, (g.w - 380, g.h - 420, g.w + 180, g.h + 120), "#BFD8B8", rng, layers=10, alpha=14, spread=0.2)
        return im

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        return im

    def panel(self, im, box, pal, rng):
        colour = self.washes[rng.randrange(len(self.washes))]
        return wash(im, box, colour, rng, layers=12, alpha=16, spread=0.08)

    def rule(self, im, x0, y, x1, pal, rng, width=2):
        return wash(im, (x0, y - 2, x1, y + 2), "#C9BBA8", rng, layers=4, alpha=60, spread=0.02)

    def badge(self, im, x, y, status, size, rng):
        word = STATUS_WORD.get(status, status)
        w = int(text_width(self.label, size, word)) + size
        h = int(size * 1.7)
        colour = self.badge_fill.get(status, DEEP["HOLD"])
        im = wash(im, (x - 4, y - 2, x + w + 4, y + h + 2), colour, rng, layers=10, alpha=70, spread=0.05)
        ImageDraw.Draw(im, "RGBA").rounded_rectangle([x + 3, y + 3, x + w - 3, y + h - 3], radius=h // 2, fill=colour)
        draw_text(im, (x + size // 2, y + (h - size) // 2 - int(size * 0.12)), word, self.label, size, "#FFFFFF")
        return im, x + w

    def contrast_pairs(self):
        p = self.pal
        out = super().contrast_pairs()
        # the darkest a panel wash gets (multiplied twice), text must still read on it
        return out + [(f"ink on {c} wash", p.panel_ink, mix(c, "#FFFFFF", 0.35)) for c in self.washes]

    def finish(self, im, rng):
        return grain(im.convert("RGB"), rng.randint(0, 9), amp=8, blur=0.9)


class Pop(Theme):
    id = "pop"
    name = "Pop colour"
    description = "Neo-brutalist: one bold colour per status, white cards with thick black outlines and hard shadows."
    best_for = "Scroll-stopping carousels; the status (bought, sold) is readable from across the room."
    radius = 22
    tones = {"NEW": "#35C46A", "ADD": "#2EC4B6", "TRIM": "#FF9F1C", "EXIT": "#FF5A5F", "HOLD": "#C9CED6",
             "REENTRY": "#7C9BFF", "NA": "#C9CED6", "title": "#FFD43B", "fund": "#7C9BFF", "closing": "#141414"}
    badge_fill = {k: "#141414" for k in DEEP}

    def palette(self, kind, tone):
        bg = self.tones.get(tone or "", self.tones.get(kind, "#FFD43B"))
        dark = contrast("#141414", bg) < contrast("#FFFFFF", bg)
        ink = "#FFFFFF" if dark else "#141414"
        muted = "#D9D9D9" if dark else "#2B2B2B"
        return Palette(bg=bg, ink=ink, muted=muted, accent=ink, line=ink, panel="#FFFFFF", panel_ink="#141414",
                       panel_muted="#4A4A4A")

    def swatches(self):
        return [self.tones["title"], self.tones["NEW"], self.tones["EXIT"], self.tones["fund"], "#141414"]

    def sample_tones(self):
        return [("move", s) for s in DEEP] + [("title", None), ("fund", None), ("closing", None)]

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        d = ImageDraw.Draw(im, "RGBA")
        r = 260
        cx, cy = g.w + r - 50, g.oy + g.hb * 0.42 + rng.randint(-120, 120)  # peeks into the right margin only
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgba(pal.ink, 40), outline=rgba(pal.ink, 255), width=5)
        for _ in range(3):
            x, y = rng.uniform(12, 44), rng.uniform(g.oy + 300, g.oy + g.hb - 300)
            d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=rgba(pal.ink, 255))
        return im

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        ImageDraw.Draw(im).rectangle([0, 0, g.w, 14], fill=pal.ink)
        return im

    def panel(self, im, box, pal, rng):
        x0, y0, x1, y1 = box
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([x0 + 12, y0 + 12, x1 + 12, y1 + 12], radius=self.radius, fill="#141414")
        d.rounded_rectangle(box, radius=self.radius, fill="#FFFFFF", outline="#141414", width=5)
        return im

    def rule(self, im, x0, y, x1, pal, rng, width=2):
        ImageDraw.Draw(im).line([x0, y, x1, y], fill=pal.line, width=3)
        return im


class Glass(Theme):
    id = "glass"
    name = "Glass gradient"
    description = "Deep violet-to-teal gradient with glowing light and frosted-glass panels. Modern app look."
    best_for = "Tech-savvy, younger audience; looks native on Instagram and Threads."
    radius = 34
    pal = Palette(bg="#2A1B5E", ink="#FFFFFF", muted="#D6D9F2", accent="#8BE9FD", line="#FFFFFF",
                  panel="#3D3A78", panel_ink="#FFFFFF", panel_muted="#DCDFF5")

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        grad = gradient([["#160F3A", "#2A1B5E", "#1B1450"], ["#2B1766", "#1A2A63", "#123B5C"], ["#1E1350", "#0F3550", "#0B3B47"]], im.size)
        orbs = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(orbs)
        for c, (cx, cy, r) in zip(["#7B5CFF", "#00B8C9", "#FF5FA2"],
                                  [(rng.randint(700, 1000), rng.randint(80, 300), 320), (rng.randint(0, 300), g.h - rng.randint(200, 550), 360),
                                   (rng.randint(400, 800), g.h // 2 + rng.randint(-170, 130), 200)]):
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgba(c, 70))
        orbs = orbs.filter(ImageFilter.GaussianBlur(110))
        out = grad.convert("RGBA")
        out.alpha_composite(orbs)
        return out.convert("RGB")

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        bar = gradient([["#8BE9FD", "#B794F6", "#FF8AC3"]], (g.w, 8))
        im.paste(bar, (0, 0))
        return im

    def panel(self, im, box, pal, rng):
        x0, y0, x1, y1 = [int(v) for v in box]
        region = im.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(24))
        mask = Image.new("L", region.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, region.width - 1, region.height - 1], radius=self.radius, fill=255)
        im.paste(region, (x0, y0), mask)
        d = ImageDraw.Draw(im, "RGBA")
        d.rounded_rectangle(box, radius=self.radius, fill=(255, 255, 255, 30), outline=(255, 255, 255, 80), width=2)
        return im

    def rule(self, im, x0, y, x1, pal, rng, width=2):
        ImageDraw.Draw(im, "RGBA").line([x0, y, x1, y], fill=(255, 255, 255, 60), width=width)
        return im


class Riso(Theme):
    id = "riso"
    name = "Risograph"
    description = "Two-ink print look: fluorescent pink and blue, halftone dots, slight misregistration and grain."
    best_for = "Creator-brand feel; distinctive and artsy while staying data-first."
    radius = 0
    pink, blue = "#FF5FA8", "#2F7DD1"
    pal = Palette(bg="#F2EEE3", ink="#22305E", muted="#4A5372", accent="#C2185B", line="#22305E",
                  panel="#F2D9E2", panel_ink="#22305E", panel_muted="#46506E")
    badge_fill = {"NEW": "#1F5FAD", "ADD": "#1F5FAD", "REENTRY": "#1F5FAD", "TRIM": "#C2185B", "EXIT": "#C2185B",
                  "HOLD": "#5A6078", "NA": "#5A6078"}

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        r = 240
        cx, cy = -r + 52, g.oy + g.hb * 0.46 + rng.randint(-150, 150)  # peeks into the left margin only
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=rgba(self.pink, 255))
        im = multiply(im, layer)
        im = halftone(im, (g.w - 54, g.oy + 140, g.w, g.oy + g.hb - 130), mix(self.blue, "#FFFFFF", 0.3), spacing=14, r=3.2, offset=(5, 3))
        return halftone(im, (0, g.oy + 104, g.w, g.oy + 132), mix(self.pink, "#FFFFFF", 0.35), spacing=12, r=2.6)

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, g.w, 10], fill=self.pink)
        return im

    def panel(self, im, box, pal, rng):
        x0, y0, x1, y1 = box
        im = halftone(im, box, mix(self.pink, "#FFFFFF", 0.5), spacing=11, r=2.4)
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rectangle([x0 + 5, y0 + 4, x1 + 5, y1 + 4], outline=rgba(self.pink, 255), width=4)
        d.rectangle(box, outline=rgba(self.blue, 255), width=4)
        return multiply(im, layer)

    def headline_fx(self, im, xy, s, size, pal, rng):
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        draw_text(layer, (xy[0] + 5, xy[1] + 4), s, self.head, size, rgba(self.pink, 255))
        im = multiply(im, layer)
        draw_text(im, xy, s, self.head, size, pal.ink)
        return im

    def finish(self, im, rng):
        return grain(im.convert("RGB"), rng.randint(0, 9), amp=12)


def screen(im: Image.Image, light: Image.Image) -> Image.Image:
    """Screen-blend an RGB light layer (black = no change) into the image: glows, sparkles, neon."""
    return ImageChops.screen(im.convert("RGB"), light.convert("RGB")).convert(im.mode)


def glow(im: Image.Image, light: Image.Image, radius: int = 14, passes: int = 2) -> Image.Image:
    halo = light.filter(ImageFilter.GaussianBlur(radius))
    for _ in range(passes):
        im = screen(im, halo)
    return screen(im, light)


def sparkle(d: ImageDraw.ImageDraw, x: float, y: float, s: float, fill) -> None:
    """A four-point star."""
    k = 0.2
    d.polygon([(x, y - s), (x + s * k, y - s * k), (x + s, y), (x + s * k, y + s * k), (x, y + s),
               (x - s * k, y + s * k), (x - s, y), (x - s * k, y - s * k)], fill=fill)


class Neon(Theme):
    id = "neon"
    name = "Neon night"
    description = "Near-black with glowing neon tubes: cyan frames, magenta accents, each status in its own neon colour."
    best_for = "Night-time posts, Reels covers and 'big move' alerts; maximum energy."
    radius = 30
    pal = Palette(bg="#08080F", ink="#FFFFFF", muted="#C3C7D9", accent="#FF2FD6", line="#2A2A40",
                  panel="#0E0E1A", panel_ink="#FFFFFF", panel_muted="#C3C7D9")
    neon = {"NEW": "#39FF88", "ADD": "#2EF2E2", "TRIM": "#FFB52E", "EXIT": "#FF4D6D", "HOLD": "#A0A7B8",
            "REENTRY": "#5CA8FF", "NA": "#A0A7B8"}
    badge_fill = {k: "#08080F" for k in DEEP}

    def swatches(self):
        return ["#08080F", "#00F0FF", "#FF2FD6", "#39FF88", "#FFB52E"]

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        light = Image.new("RGB", im.size, "black")
        d = ImageDraw.Draw(light)
        top = g.h - 330 if not g.oy else g.oy + g.hb + 24  # a story keeps its floor below the footer
        for x in range(0, g.w, 90):  # faint perspective grid at the bottom, like a synthwave floor
            d.line([g.w / 2 + (x - g.w / 2) * 0.25, top, x, g.h], fill=(40, 10, 60), width=2)
        for y in (top, top + 30, top + 75, top + 135, top + 210):
            d.line([0, y, g.w, y], fill=(40, 10, 60), width=2)
        return screen(im, light)

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        light = Image.new("RGB", im.size, "black")
        ImageDraw.Draw(light).line([60, 14, g.w - 60, 14], fill=rgb("#FF2FD6"), width=4)
        return glow(im, light, 10)

    def panel(self, im, box, pal, rng):
        ImageDraw.Draw(im).rounded_rectangle(box, radius=self.radius, fill=pal.panel)
        light = Image.new("RGB", im.size, "black")
        ImageDraw.Draw(light).rounded_rectangle(box, radius=self.radius, outline=rgb("#00E5F5"), width=4)
        return glow(im, light, 16)

    def rule(self, im, x0, y, x1, pal, rng, width=2):
        ImageDraw.Draw(im).line([x0, y, x1, y], fill=pal.line, width=2)
        return im

    def badge(self, im, x, y, status, size, rng):
        word = STATUS_WORD.get(status, status)
        w = int(text_width(self.label, size, word)) + size
        h = int(size * 1.7)
        colour = self.neon.get(status, "#A0A7B8")
        light = Image.new("RGB", im.size, "black")
        ImageDraw.Draw(light).rounded_rectangle([x, y, x + w, y + h], radius=h // 2, outline=rgb(colour), width=3)
        im = glow(im, light, 9)
        draw_text(im, (x + size // 2, y + (h - size) // 2 - int(size * 0.12)), word, self.label, size, colour)
        return im, x + w

    def contrast_pairs(self):
        out = [p for p in super().contrast_pairs() if not p[0].startswith("badge")]
        return out + [(f"badge {s}", c, self.pal.bg) for s, c in self.neon.items()]

    def headline_fx(self, im, xy, s, size, pal, rng):
        light = Image.new("RGB", im.size, "black")
        draw_text(light, xy, s, self.head, size, rgb("#FF2FD6"))
        im = screen(im, light.filter(ImageFilter.GaussianBlur(12)))
        draw_text(im, xy, s, self.head, size, pal.ink)
        return im


class Sparkle(Theme):
    id = "sparkle"
    name = "Sparkle"
    description = "Midnight plum with gold glitter and twinkling stars; gold-edged panels. Celebratory but classy."
    best_for = "Milestones, year-end and 'best month' round-ups; special-occasion posts."
    radius = 26
    gold = "#F5C451"
    pal = Palette(bg="#160C24", ink="#FFFFFF", muted="#D9CDE6", accent="#F5C451", line="#3A2A52",
                  panel="#22143A", panel_ink="#FFFFFF", panel_muted="#DCD0EA")

    def swatches(self):
        return ["#160C24", "#22143A", "#F5C451", "#FFF3C4", "#FFFFFF"]

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        grad = gradient([["#1E0F33", "#160C24", "#0F0A1E"], ["#160C24", "#120A20", "#1C0E2E"], ["#0E081A", "#160C24", "#22103A"]], im.size)
        im = grad
        light = Image.new("RGB", im.size, "black")
        d = ImageDraw.Draw(light)
        for _ in range(700):  # glitter: bright in the free strips, a faint dust elsewhere
            bright = rng.random() < 0.55
            x, y = zone_point(rng, g) if bright else (rng.uniform(0, g.w), rng.uniform(0, g.h))
            r = rng.choice([0.8, 1.0, 1.2, 1.6, 2.2]) if bright else rng.choice([0.6, 0.8, 1.0])
            c = rng.choice([(245, 196, 81), (255, 236, 170), (255, 255, 255), (230, 170, 60)])
            a = rng.uniform(0.4, 0.95) if bright else rng.uniform(0.12, 0.3)
            d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(v * a) for v in c))
        stars = Image.new("RGB", im.size, "black")
        ds = ImageDraw.Draw(stars)
        for _ in range(16):
            x, y = zone_point(rng, g)
            sparkle(ds, x, y, rng.uniform(7, 16), (255, 240, 200))
        im = screen(im, light)
        return glow(im, stars, 6, passes=1)

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        bar = gradient([["#B8862B", "#F5C451", "#FFF0B8", "#F5C451", "#B8862B"]], (g.w, 8))
        im.paste(bar, (0, 0))
        return im

    def panel(self, im, box, pal, rng):
        d = ImageDraw.Draw(im, "RGBA")
        d.rounded_rectangle(box, radius=self.radius, fill=rgba(pal.panel, 235), outline=rgba(self.gold, 200), width=2)
        x0, y0, x1, y1 = box
        light = Image.new("RGB", im.size, "black")
        sparkle(ImageDraw.Draw(light), x1 - 6, y0 + 6, 16, (255, 236, 170))
        return glow(im, light, 5, passes=1)


class Festive(Theme):
    id = "festive"
    name = "Festive"
    description = "Deep maroon with a marigold garland, string lights and confetti; cream panels with gold borders."
    best_for = "Festival-season posts (Diwali, New Year, Holi month) and celebratory specials."
    radius = 26
    pal = Palette(bg="#4A0D24", ink="#FFFFFF", muted="#F3D9C9", accent="#FFB000", line="#7A2440",
                  panel="#FFF4E0", panel_ink="#3B0A1D", panel_muted="#6B3A2E")

    def swatches(self):
        return ["#4A0D24", "#FF8F00", "#FFC93C", "#FFF4E0", "#E0115F"]

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        im = gradient([["#5C1030", "#4A0D24", "#3A0A1C"], ["#4A0D24", "#3E0B20", "#4A0D24"], ["#3A0A1C", "#4A0D24", "#5C1030"]], im.size)
        lights = Image.new("RGB", im.size, "black")
        dl = ImageDraw.Draw(lights)
        for _ in range(30):  # soft string-light bokeh in the margins
            (x, y), r = zone_point(rng, g), rng.uniform(8, 20)
            c = rng.choice([(255, 176, 0), (255, 120, 40), (255, 220, 140)])
            dl.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(v * 0.55) for v in c))
        im = glow(im, lights, 12, passes=1)
        d = ImageDraw.Draw(im, "RGBA")
        # marigold garland: a sagging string of orange and yellow flowers along the top
        n = 54  # above the header text (which starts at y=46)
        for i in range(n + 1):
            t = i / n
            x = -10 + t * (g.w + 20)
            y = g.oy + 12 + math.sin(t * math.pi * 4) ** 2 * 8
            c = ["#FF8F00", "#FFB000", "#FF6F00", "#FFC93C"][i % 4]
            r = 11 + (i % 2) * 2
            d.ellipse([x - r, y - r, x + r, y + r], fill=c)
            d.ellipse([x - r * 0.45, y - r * 0.45, x + r * 0.45, y + r * 0.45], fill=rgba("#C25E00", 160))
        for _ in range(70 if not g.oy else 150):  # confetti
            x, y = zone_point(rng, g)
            c = rng.choice(["#FFC93C", "#FF6F91", "#2EC4B6", "#FFFFFF", "#FF8F00"])
            a = rng.uniform(0, 6.28)
            s = rng.uniform(4, 9)
            d.polygon([(x + math.cos(a) * s * 1.8, y + math.sin(a) * s * 1.8), (x + math.cos(a + 1.6) * s, y + math.sin(a + 1.6) * s),
                       (x - math.cos(a) * s * 1.8, y - math.sin(a) * s * 1.8), (x - math.cos(a + 1.6) * s, y - math.sin(a + 1.6) * s)],
                      fill=rgba(c, 210))
        return im

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        return im

    def panel(self, im, box, pal, rng):
        x0, y0, x1, y1 = box
        d = ImageDraw.Draw(im, "RGBA")
        d.rounded_rectangle([x0 + 6, y0 + 8, x1 + 6, y1 + 8], radius=self.radius, fill=(0, 0, 0, 70))
        d.rounded_rectangle(box, radius=self.radius, fill=pal.panel, outline="#FFB000", width=4)
        d.rounded_rectangle([x0 + 9, y0 + 9, x1 - 9, y1 - 9], radius=self.radius - 8, outline=rgba("#FFB000", 120), width=1)
        return im


class Confetti(Theme):
    id = "confetti"
    name = "Confetti"
    description = "Bright white with colourful confetti, playful shapes and a rainbow top bar. Lively and friendly."
    best_for = "Beginner-friendly explainers and good-news months; light and cheerful."
    radius = 28
    colours = ["#FF5D8F", "#FFB703", "#3A86FF", "#8338EC", "#06D6A0", "#FB5607"]
    pal = Palette(bg="#FFFFFF", ink="#1B1B3A", muted="#4E4E6A", accent="#8338EC", line="#E4E4F0",
                  panel="#F3F0FF", panel_ink="#1B1B3A", panel_muted="#4E4E6A")

    def swatches(self):
        return self.colours[:5]

    def background(self, im, pal, rng, kind, g=PORTRAIT):
        d = ImageDraw.Draw(im, "RGBA")
        for _ in range(80 if not g.oy else 180):
            # keep confetti in the margins and corners so it never sits under text
            x, y = zone_point(rng, g)
            c = rgba(rng.choice(self.colours), 230)
            shape = rng.randrange(3)
            s = rng.uniform(5, 11)
            if shape == 0:
                d.ellipse([x - s / 1.4, y - s / 1.4, x + s / 1.4, y + s / 1.4], fill=c)
            elif shape == 1:
                a = rng.uniform(0, 6.28)
                d.polygon([(x + math.cos(a) * s * 1.7, y + math.sin(a) * s * 1.7), (x + math.cos(a + 1.5) * s * 0.7, y + math.sin(a + 1.5) * s * 0.7),
                           (x - math.cos(a) * s * 1.7, y - math.sin(a) * s * 1.7), (x - math.cos(a + 1.5) * s * 0.7, y - math.sin(a + 1.5) * s * 0.7)], fill=c)
            else:
                pts = [(x + i * 5, y + math.sin(i * 1.2) * 5) for i in range(6)]
                d.line(pts, fill=c, width=4, joint="curve")
        return im

    def accent_mark(self, im, pal, rng, g=PORTRAIT):
        d = ImageDraw.Draw(im)
        w = g.w / len(self.colours)
        for i, c in enumerate(self.colours):
            d.rectangle([i * w, 0, (i + 1) * w + 1, 12], fill=c)
        return im

    def panel(self, im, box, pal, rng):
        x0, y0, x1, y1 = box
        d = ImageDraw.Draw(im, "RGBA")
        c = rng.choice(self.colours)
        d.rounded_rectangle(box, radius=self.radius, fill=mix(c, "#FFFFFF", 0.9))
        d.rounded_rectangle([x0, y0, x0 + 12, y1], radius=6, fill=c)
        return im

    def contrast_pairs(self):
        return super().contrast_pairs() + [(f"ink on {c} panel", self.pal.panel_ink, mix(c, "#FFFFFF", 0.9)) for c in self.colours]


THEMES: dict[str, Theme] = {t.id: t for t in (Theme(), Newsprint(), Pencil(), Marker(), Watercolour(), Pop(), Glass(), Riso(), Neon(), Sparkle(), Festive(), Confetti())}
DEFAULT_THEME = "midnight"


def get(theme_id: str | None) -> Theme:
    if theme_id is None:
        return THEMES[DEFAULT_THEME]
    if theme_id not in THEMES:
        raise KeyError(f"Unknown style '{theme_id}'. Styles: {', '.join(THEMES)}")
    return THEMES[theme_id]
