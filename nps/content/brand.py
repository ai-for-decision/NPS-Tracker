"""Brand kit for the post cards: channel name, @handle, accent colour and logo. Set once (in the app's Post styles
page or by editing content/brand.yaml), used by every style and size.

  content/brand.yaml        channel_name, handle, accent
  content/brand/logo.png    the logo (any PNG/JPEG upload is checked, resized to at most 512 px and saved as PNG)

Both live in the repo so the 9am routine draws the same cards as the Mac.
"""

from __future__ import annotations

import base64
import binascii
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from PIL import Image, UnidentifiedImageError

from nps import config

BRAND_FILE = config.ROOT / "content" / "brand.yaml"
LOGO_FILE = config.ROOT / "content" / "brand" / "logo.png"
MAX_LOGO_BYTES = 2_000_000
_HANDLE = re.compile(r"^@[A-Za-z0-9._]{1,30}$")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class BrandError(ValueError):
    """A brand setting that can't be used; the message says why in plain words."""


@dataclass(eq=False)
class Brand:
    channel_name: str = config.CHANNEL_NAME
    handle: str = ""
    accent: str | None = None
    logo: Image.Image | None = field(default=None, repr=False)

    def stamp(self) -> str:
        """Changes whenever the brand changes (used to refresh cached previews)."""
        parts = [self.channel_name, self.handle, self.accent or ""]
        for p in (BRAND_FILE, LOGO_FILE):
            parts.append(str(p.stat().st_mtime_ns) if p.exists() else "-")
        return "|".join(parts)


def load() -> Brand:
    data = {}
    try:
        data = yaml.safe_load(BRAND_FILE.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        data = {}
    name = str(data.get("channel_name") or config.CHANNEL_NAME).strip()[:80] or config.CHANNEL_NAME
    handle = str(data.get("handle") or "").strip()
    accent = str(data.get("accent") or "").strip() or None
    logo = None
    if LOGO_FILE.exists():
        try:
            with Image.open(LOGO_FILE) as im:
                logo = im.convert("RGBA")
        except (OSError, UnidentifiedImageError):
            logo = None
    return Brand(name, handle if _HANDLE.match(handle) else "", accent if accent and _HEX.match(accent) else None, logo)


def check(channel_name: str, handle: str, accent: str | None) -> tuple[str, str, str | None]:
    name = " ".join(channel_name.split())
    if not 2 <= len(name) <= 80:
        raise BrandError("Channel name: 2 to 80 characters.")
    handle = handle.strip()
    if handle and not handle.startswith("@"):
        handle = "@" + handle
    if handle and not _HANDLE.match(handle):
        raise BrandError("Handle: @ then up to 30 letters, digits, dots or underscores (like Instagram).")
    accent = (accent or "").strip() or None
    if accent and not _HEX.match(accent):
        raise BrandError("Accent colour: a hex colour like #F2B705.")
    return name, handle, accent.upper() if accent else None


def save(channel_name: str, handle: str, accent: str | None) -> Brand:
    name, handle, accent = check(channel_name, handle, accent)
    BRAND_FILE.parent.mkdir(parents=True, exist_ok=True)
    BRAND_FILE.write_text(
        "# Brand kit for the post card images (edit here or in the app: Content studio > Post styles > Brand).\n"
        + yaml.safe_dump({"channel_name": name, "handle": handle, "accent": accent}, allow_unicode=True, sort_keys=False),
        encoding="utf-8")
    return load()


def save_logo(data_url: str) -> Path:
    """Accept a data: URL (what a browser file picker gives), check it really is an image, save it as PNG."""
    m = re.match(r"^data:image/(png|jpeg|jpg|webp);base64,(.+)$", data_url.strip(), re.S)
    if not m:
        raise BrandError("Logo: choose a PNG or JPEG image.")
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise BrandError("Logo: the file could not be read.") from None
    if len(raw) > MAX_LOGO_BYTES:
        raise BrandError(f"Logo: at most {MAX_LOGO_BYTES // 1_000_000} MB.")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            logo = im.convert("RGBA")
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise BrandError("Logo: that file is not an image this tool can read.") from None
    if min(logo.size) < 16:
        raise BrandError("Logo: the image is too small (at least 16 × 16 pixels).")
    logo.thumbnail((512, 512), Image.Resampling.LANCZOS)
    LOGO_FILE.parent.mkdir(parents=True, exist_ok=True)
    logo.save(LOGO_FILE, "PNG", optimize=True)
    return LOGO_FILE


def remove_logo() -> None:
    LOGO_FILE.unlink(missing_ok=True)
