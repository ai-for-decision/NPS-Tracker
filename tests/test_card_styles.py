"""Post-card styles (nps/content/card_themes.py + cards.py): every style is readable (WCAG AA contrast), draws
numbers in Inter, renders every card type at Instagram size, and is deterministic. No database needed."""

import hashlib

import pytest

from nps.content import card_themes, cards
from nps.content.card_themes import THEMES

MONTH = "2026-10-01"
ROW = {"fund": "Quant Multi Asset Allocation Fund", "scheme_key": "Q", "holding": "JIO PLATFORMS LIMITED", "group": "Equity",
       "status": "NEW", "w_prev": 0.0, "w": 6.31, "flow_cr": 421.7, "dq_pct": None, "month": MONTH, "prev_month": "2026-09-01"}
OTHER = {**ROW, "fund": "Sundaram Multi Asset Allocation Fund", "status": "TRIM", "w_prev": 1.03, "w": 0.73, "flow_cr": -19.2, "dq_pct": -28.2}
FUND = {"type": "fund", "fund": "Quant Multi Asset Allocation Fund", "scheme_key": "Q", "month": MONTH, "prev_month": "2026-09-01",
        "aum_cr": 6685, "aum_prev_cr": 6608, "moves": [ROW, {**OTHER, "holding": "ITC LTD", "status": "ADD"}]}


def test_twelve_styles_with_names_and_descriptions():
    assert len(THEMES) == 12 and card_themes.DEFAULT_THEME in THEMES
    assert {"pencil", "marker", "watercolour", "neon", "sparkle", "festive", "confetti"} <= set(THEMES)
    for t in THEMES.values():
        assert t.name and len(t.description) > 30 and t.best_for and len(t.swatches()) >= 4


@pytest.mark.parametrize("tid", list(THEMES))
def test_every_text_colour_meets_wcag_aa(tid):
    bad = [(n, round(card_themes.contrast(a, b), 2)) for n, a, b in THEMES[tid].contrast_pairs()
           if card_themes.contrast(a, b) < 4.5]
    assert not bad, bad


@pytest.mark.parametrize("tid", list(THEMES))
def test_numbers_are_always_inter_with_tabular_digits(tid):
    assert THEMES[tid].num.file.startswith("Inter") and THEMES[tid].num.numeric


def test_missing_glyphs_fall_back_to_inter():
    marker = card_themes.Face("PermanentMarker-Regular.ttf")
    assert not card_themes.has_glyph(marker.file, None, "₹") and not card_themes.has_glyph(marker.file, None, "→")
    assert card_themes.has_glyph(marker.file, None, "A")
    runs = card_themes._runs(marker, "₹6,685 → up")
    assert [f.file for f, _ in runs][0].startswith("Inter") and any(f.file.startswith("Permanent") for f, _ in runs)


@pytest.mark.parametrize("tid", list(THEMES))
def test_every_card_type_renders_at_instagram_size(tid):
    ims = [cards.title_card("Multi Asset October 2026", MONTH, "Multi", ["Quant Multi Asset Allocation Fund"], 1, 4, tid),
           cards.fund_card(FUND, "Multi", 2, 4, tid),
           cards.move_card(ROW, [OTHER], MONTH, "Multi", 3, 4, tid),
           cards.closing_card("Not investment advice.", MONTH, "Multi", 4, 4, tid)]
    for im in ims:
        assert im.size == (1080, 1350) and im.mode == "RGB"
        lo, hi = im.convert("L").getextrema()
        assert hi - lo > 100  # something was drawn with contrast, not a blank page


@pytest.mark.parametrize("tid", ["pencil", "watercolour", "sparkle", "festive", "riso", "confetti"])
def test_textured_styles_are_deterministic(tid):
    a = cards.move_card(ROW, [OTHER], MONTH, "Multi", 3, 4, tid).tobytes()
    b = cards.move_card(ROW, [OTHER], MONTH, "Multi", 3, 4, tid).tobytes()
    assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()


def test_unknown_style_is_refused():
    with pytest.raises(KeyError):
        card_themes.get("comic-sans")
