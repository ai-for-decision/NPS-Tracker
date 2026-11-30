"""Card editor, brand kit and sizes: what can be edited (words, which cards, names, which funds) and what can't
(every number); brand settings and logo checks; square and story sizes. Same hand-made database as test_annotate."""

import base64
import io
import json

import pytest
from PIL import Image

from nps.content import brand, card_themes, cards, edits, posts
from tests.test_annotate import B, MART, Q, TALK, _saved_session, client, db  # noqa: F401  (fixtures)

RELIANCE, BOB, QUANT, BARODA = "holding:RELIANCE INDUSTRIES LTD.", "holding:BANK OF BARODA", f"fund:{Q}", f"fund:{B}"


@pytest.fixture
def sid(client):
    return _saved_session(client, TALK).stem


def _url(sid, rest=""):
    return f"/api/annotate/sessions/{sid}/edits{rest}"


def test_editor_lists_every_card_and_the_automatic_choice(client, sid):
    d = client.get(_url(sid)).json()
    assert d["default_keys"] == [QUANT, RELIANCE, BARODA, BOB] and d["max_cards"] == 18
    bob = next(c for c in d["candidates"] if c["key"] == BOB)
    assert bob["kind"] == "holding" and bob["headline_fund"] == B and {f["scheme_key"] for f in bob["funds"]} == {Q, B}
    assert d["defaults"]["cta"] == cards.DEFAULT_CTA and d["edits"]["slides"] is None


def test_words_order_names_and_funds_apply_everywhere(client, db, sid):
    body = {"title": "Two funds, two big moves", "subtitle": "October in short", "cta": "", "closing_text": "Thanks!",
            "slides": [BOB, QUANT], "cards": {BOB: {"name": "Bank of Baroda", "fund": Q, "others": []},
                                              QUANT: {"name": "Quant Multi Asset"}}}
    r = client.put(_url(sid), json=body)
    assert r.status_code == 200, r.text
    assert [p["entity"] for p in r.json()["pages"]] == ["Two funds, two big moves", "Bank of Baroda", "Quant Multi Asset", "Disclaimer"]
    saved = json.loads(edits.path_for(sid).read_text())
    assert saved["slides"] == [BOB, QUANT] and saved["cards"][BOB] == {"name": "Bank of Baroda", "fund": Q, "others": []}

    plan = posts.plan_posts(posts.config.SESSIONS_DIR / f"{sid}.json", db)
    bob = plan.slides[0]
    assert bob["primary"]["scheme_key"] == Q and bob["others"] == [] and bob["display"] == "Bank of Baroda"
    q_bob = next(m for m in MART if m[0] == Q and m[1] == 1)
    assert bob["primary"]["flow_cr"] == round(q_bob[5] / 1e9, 1) and bob["primary"]["status"] == q_bob[2]  # numbers: the mart row

    res = posts.make_posts(posts.config.SESSIONS_DIR / f"{sid}.json", db=db)
    meta = json.loads((res.folder / "cards.json").read_text())
    assert meta["edited"] and [p.name for p in res.images] == ["01-title.png", "02-bank-of-baroda.png",
                                                                "03-quant-multi-asset-allocation-fund.png", "04-closing.png"]
    facts = (res.folder / "facts.md").read_text()
    assert "BANK OF BARODA (card shows: Bank of Baroda)" in facts
    assert "- title on the first card: Two funds, two big moves" in (res.folder / "prompt_for_claude.md").read_text()

    assert client.delete(_url(sid)).status_code == 200 and not edits.path_for(sid).exists()
    assert client.get(_url(sid)).json()["edits"]["title"] is None


@pytest.mark.parametrize("body,expect", [
    ({"title": "Reliance fell 12.5%"}, "12.5%"),                    # a number that is on no card
    ({"cards": {RELIANCE: {"name": "Tata Steel"}}}, "recognisable"),  # renaming to another company
    ({"cards": {RELIANCE: {"name": "Reliance 9.99%"}}}, "numbers are not allowed"),
    ({"cards": {BOB: {"fund": "MFNOPE:X"}}}, "headline fund"),
    ({"cards": {BOB: {"others": [Q, Q]}}}, "different funds"),
    ({"cards": {QUANT: {"others": [B]}}}, "only on a holding"),
    ({"slides": [BOB, BOB]}, "listed twice"),
    ({"slides": ["holding:NOT IN SESSION"]}, "not in this session"),
    ({"slides": []}, "at least one card"),
])
def test_edits_that_would_change_or_invent_numbers_are_refused(client, sid, body, expect):
    r = client.put(_url(sid), json=body)
    assert r.status_code == 400 and any(expect in p for p in r.json()["detail"]["problems"]), r.text
    assert not edits.path_for(sid).exists()


def test_a_card_number_may_be_quoted_in_a_title(client, sid):
    assert client.put(_url(sid), json={"title": "Quant exits Reliance: 8.50% of the fund sold"}).status_code == 200


@pytest.mark.parametrize("body", [{"cards": {RELIANCE: {"flow_cr": 999}}}, {"w": 1.0}, {"slides": [f"x{i}" for i in range(19)]}])
def test_no_number_field_exists_and_limits_hold(client, sid, body):
    assert client.put(_url(sid), json=body).status_code == 422


def test_live_preview_uses_unsaved_edits(client, sid):
    r = client.post(f"/api/annotate/sessions/{sid}/preview", params={"style": "pencil", "size": "square", "key": BOB},
                    json={"cards": {BOB: {"name": "Bank of Baroda"}}})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(r.content)) as im:
        assert im.size == (540, 540)
    bad = client.post(f"/api/annotate/sessions/{sid}/preview", params={"key": "title"}, json={"title": "Up 77.7%"})
    assert bad.status_code == 400 and "77.7%" in bad.json()["detail"]["problems"][0]
    gone = client.post(f"/api/annotate/sessions/{sid}/preview", params={"key": RELIANCE}, json={"slides": [BOB]})
    assert gone.status_code == 404
    assert not edits.path_for(sid).exists()  # previews never save


# --- brand kit --------------------------------------------------------------------------------------------------

def _png_data_url(size=(64, 32), colour=(225, 29, 72, 255)) -> str:
    buf = io.BytesIO()
    Image.new("RGBA", size, colour).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_brand_kit_save_and_checks(client):
    b = client.get("/api/annotate/brand").json()
    assert b["channel_name"] == posts.config.CHANNEL_NAME and b["handle"] == "" and not b["has_logo"]
    r = client.put("/api/annotate/brand", json={"channel_name": "  My   Channel ", "handle": "mychannel", "accent": "#e11d48"})
    assert r.json() | {"version": ""} == {"channel_name": "My Channel", "handle": "@mychannel", "accent": "#E11D48",
                                          "has_logo": False, "version": ""}
    for bad in ({"channel_name": "X", "handle": ""}, {"channel_name": "Ok name", "handle": "@has space"},
                {"channel_name": "Ok name", "accent": "red"}):
        assert client.put("/api/annotate/brand", json=bad).status_code == 400, bad
    styles = client.get("/api/annotate/styles").json()["styles"]
    assert {s["brand_accent"] for s in styles} <= {"exact", "adjusted"} and any(s["brand_accent"] == "adjusted" for s in styles)


def test_logo_upload_is_checked_and_drawn(client, sid):
    assert client.put("/api/annotate/brand/logo", json={"data_url": "data:text/html;base64,PGgxPg=="}).status_code == 400
    assert client.put("/api/annotate/brand/logo", json={"data_url": "data:image/png;base64," + base64.b64encode(b"not an image").decode()}).status_code == 400
    assert client.put("/api/annotate/brand/logo", json={"data_url": _png_data_url((8, 8))}).status_code == 400
    before = client.get(f"/api/annotate/sessions/{sid}/render/midnight/1.png", params={"w": 1080}).content
    r = client.put("/api/annotate/brand/logo", json={"data_url": _png_data_url((2000, 1000))})
    assert r.status_code == 200 and r.json()["has_logo"]
    with Image.open(brand.LOGO_FILE) as lg:
        assert max(lg.size) == 512  # resized
    after = client.get(f"/api/annotate/sessions/{sid}/render/midnight/1.png", params={"w": 1080}).content
    assert before != after  # cache refreshed: the logo is on the card now
    assert client.get("/api/annotate/brand/logo.png").headers["content-type"] == "image/png"
    assert not client.delete("/api/annotate/brand/logo").json()["has_logo"]


@pytest.mark.parametrize("colour", ["#E11D48", "#FFE14D", "#1D4ED8", "#000000", "#FFFFFF"])
def test_brand_accent_is_adjusted_only_as_needed_to_stay_readable(colour):
    for t in card_themes.THEMES.values():
        for kind, tone in t.sample_tones():
            bg = t.palette(kind, tone).bg
            c = card_themes.readable(colour, bg)
            assert card_themes.contrast(c, bg) >= 4.5
            if card_themes.contrast(colour, bg) >= 4.5:
                assert c == colour


# --- sizes ------------------------------------------------------------------------------------------------------

ROW = {"fund": "Quant Multi Asset Allocation Fund", "scheme_key": "Q", "holding": "JIO PLATFORMS LIMITED", "group": "Equity",
       "status": "NEW", "w_prev": 0.0, "w": 6.31, "flow_cr": 421.7, "dq_pct": None, "month": "2026-10-01", "prev_month": "2026-09-01"}


@pytest.mark.parametrize("tid", list(card_themes.THEMES))
@pytest.mark.parametrize("size,wh", [("square", (1080, 1080)), ("story", (1080, 1920))])
def test_every_style_in_square_and_story(tid, size, wh):
    kit = brand.Brand(handle="@demo", accent="#E11D48")
    im = cards.move_card(ROW, [dict(ROW, fund="Other Fund")], "2026-10-01", "Multi", 2, 3, tid, size, kit, name="Jio Platforms")
    assert im.size == wh
    im2 = cards.closing_card("Not investment advice. " * 12, "2026-10-01", "Multi", 3, 3, tid, size, kit)
    assert im2.size == wh


def test_story_zones_include_space_above_and_below():
    g = card_themes.SIZES["story"]
    zones = g.zones()
    assert (0, 0, 1080, g.oy - 20) in zones and any(z[1] == g.oy + g.hb + 20 for z in zones)
    assert card_themes.SIZES["square"].compact and not card_themes.SIZES["portrait"].compact


def test_render_and_export_in_each_size(client, sid):
    for size, h in (("portrait", 338), ("square", 270), ("story", 480)):
        r = client.get(f"/api/annotate/sessions/{sid}/render/neon/2.jpg", params={"w": 270, "size": size})
        with Image.open(io.BytesIO(r.content)) as im:
            assert im.size == (270, h), size
    assert client.get(f"/api/annotate/sessions/{sid}/render/neon/2.jpg", params={"size": "banner"}).status_code == 404
    z = client.get(f"/api/annotate/sessions/{sid}/export/neon.zip", params={"size": "story", "format": "jpg"})
    assert z.status_code == 200 and "story" in z.headers["content-disposition"]


def test_default_size_with_style(client):
    r = client.put("/api/annotate/styles/default", json={"style": "festive", "size": "story"})
    assert r.json() == {"default": "festive", "default_size": "story"}
    assert posts.default_size() == "story" and "default_size: story" in posts.STYLE_FILE.read_text()
    assert client.put("/api/annotate/styles/default", json={"style": "festive", "size": "banner"}).status_code == 404
