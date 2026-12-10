"""Live annotator (/api/annotate, nps annotate posts/check): name matching, card numbers, session logs, CORS,
branded cards and the posts prompt. Uses a small hand-made database (test numbers, not real fund data) and
temporary folders; no network."""

import json
import re
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from nps import config, raw_store
from nps.api.app import create_app
import io
import zipfile

from nps.content import annotate, cards, glossary, posts
from nps.content.transcript import Segment
from nps.db import DB

OCT, SEP = date(2026, 10, 1), date(2026, 9, 1)
Q, B, C = "MFQUANT:Multi Asset Allocation Fund", "MFBARODA:Multi Asset Fund", "MFCANARA:Multi Asset Allocation Fund"
ROOT = Path(__file__).resolve().parent.parent

# instrument_id -> (asset_type, name)
INSTRUMENTS = {1: ("equity", "BANK OF BARODA"), 2: ("equity", "RELIANCE INDUSTRIES LTD."),
               3: ("equity", "JIO PLATFORMS LIMITED"), 4: ("foreign_equity", "SK Hynix Inc"),
               5: ("equity", "JIO FINANCIAL SERVICES LIMITED")}
# October mart rows: (scheme, instrument, status, w_prev_e6, w_e6, flow_paise, dq_pct_e4)
MART = [
    (Q, 2, "EXIT", 8_501_234, 0, -551_049_000_000, None),
    (Q, 3, "NEW", None, 6_309_876, 421_712_000_000, None),
    (Q, 1, "ADD", 240_000, 1_640_400, 93_840_000_000, 5_791_234),
    (Q, 4, "HOLD", 1_000_000, 1_010_000, 0, 12_000),
    (B, 1, "TRIM", 2_000_000, 1_499_000, -14_040_000_000, -250_000),
    (B, 2, "ADD", 3_000_000, 3_500_000, 20_000_000_000, 160_000),
    (B, 5, "HOLD", 500_000, 510_000, 100_000_000, 0),
]


def _seed(db: DB) -> None:
    raw = raw_store.store(db, "test", httpx.Response(200, content=b"x", request=httpx.Request("GET", "https://x/y")))
    t = db.t
    with db.engine.begin() as c:
        for pfm, name, short in (("MFQUANT", "Quant Mutual Fund", "quant"), ("MFBARODA", "Baroda BNP Paribas Mutual Fund", "Baroda BNP Paribas"),
                                 ("MFCANARA", "Canara Robeco Mutual Fund", "Canara Robeco")):
            c.execute(t.pension_fund.insert().values(pfm_id=pfm, name=name, short_name=short))
        for key, pfm, disp in ((Q, "MFQUANT", "Quant Multi Asset Allocation Fund"), (B, "MFBARODA", "Baroda BNP Paribas Multi Asset Fund"),
                               (C, "MFCANARA", "Canara Robeco Multi Asset Allocation Fund")):
            c.execute(t.scheme.insert().values(scheme_key=key, pfm_id=pfm, family=key.split(":")[1], category="Multi", display_name=disp))
        pid = 0
        for key, months in ((Q, (SEP, OCT)), (B, (SEP, OCT)), (C, (SEP,))):
            for m in months:
                pid += 1
                c.execute(t.portfolio_file.insert().values(id=pid, raw_file_id=raw.raw_file_id, pf=key[:8], scheme_key=key,
                                                           sheet=f"s{pid}", month=m, parser="test", status="loaded"))
                c.execute(t.scheme_month.insert().values(scheme_key=key, month=m, as_of=m, portfolio_file_id=pid,
                                                         aum_paise=66_851_234_000_000 if m == OCT else 66_079_000_000_000))
        for i, (a, n) in INSTRUMENTS.items():
            c.execute(t.instrument.insert().values(instrument_id=i, asset_type=a, name=n))
        for key, i, st, wp, w, fl, dq in MART:
            c.execute(t.mart_holding_change.insert().values(
                scheme_key=key, month=OCT, instrument_id=i, leg="long", prev_month=SEP, v_paise=max(fl, 0) + 1,
                w_e6=w, w_prev_e6=wp, flow_paise=fl, dq_pct_e4=dq, status=st, negligible_base=False, months_held=1,
                estimated=False))


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(config, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(config, "POSTS_DIR", tmp_path / "posts")
    d = DB(f"sqlite:///{tmp_path / 't.db'}")
    _seed(d)
    return d


@pytest.fixture
def client(db):
    return TestClient(create_app(lambda: db))


def _ents(r):
    return {e["name"]: e for e in r["entities"]}


def _match(client, text):
    r = client.post("/api/annotate/match", json={"text": text, "month": "2026-10", "category": "Multi"})
    assert r.status_code == 200, r.text
    return r.json()


# --- entities and cards --------------------------------------------------------------------------------------

def test_entities_list_funds_holdings_topics_with_aliases_and_cards(client):
    r = client.get("/api/annotate/entities", params={"month": "2026-10", "category": "Multi"}).json()
    e = _ents(r)
    quant = e["Quant Multi Asset Allocation Fund"]
    assert quant["kind"] == "fund" and "quant" in quant["aliases"]
    assert quant["card"]["aum_cr"] == 66851 and quant["card"]["aum_prev_cr"] == 66079
    assert [m["holding"] for m in quant["card"]["moves"]] == ["RELIANCE INDUSTRIES LTD.", "JIO PLATFORMS LIMITED", "BANK OF BARODA"]
    assert e["Canara Robeco Multi Asset Allocation Fund"]["card"] == {
        "type": "fund", "fund": "Canara Robeco Multi Asset Allocation Fund", "scheme_key": C, "month": "2026-10-01", "no_data": True}
    bob = e["BANK OF BARODA"]["card"]
    assert [x["fund"] for x in bob["rows"]] == ["Quant Multi Asset Allocation Fund", "Baroda BNP Paribas Multi Asset Fund"]  # biggest ₹ first
    assert e["Gold"]["kind"] == "topic" and e["Gold"]["card"] is None
    assert client.get("/api/annotate/entities", params={"month": "Oct"}).status_code == 400


def test_card_numbers_equal_the_mart_rows(client):
    """Every number on every card is the mart row, converted once (facts.move_row): % with 2 decimals, ₹ crore with 1."""
    r = client.get("/api/annotate/entities", params={"month": "2026-10", "category": "Multi"}).json()
    names = {Q: "Quant Multi Asset Allocation Fund", B: "Baroda BNP Paribas Multi Asset Fund"}
    want = {(names[k], INSTRUMENTS[i][1]): (st, None if wp is None else round(wp / 1e6, 2), round(w / 1e6, 2),
                                             round(fl / 1e9, 1), None if dq is None else round(dq / 1e4, 1))
            for k, i, st, wp, w, fl, dq in MART}
    seen = 0
    for e in r["entities"]:
        for row in annotate.card_moves(e["card"]):
            assert (row["status"], row["w_prev"], row["w"], row["flow_cr"], row["dq_pct"]) == want[(row["fund"], row["holding"])]
            seen += 1
    assert seen >= len(MART)
    reliance = _ents(r)["RELIANCE INDUSTRIES LTD."]["card"]["rows"][0]
    assert reliance == {"fund": "Quant Multi Asset Allocation Fund", "scheme_key": Q, "holding": "RELIANCE INDUSTRIES LTD.",
                        "group": "Equity", "status": "EXIT", "w_prev": 8.5, "w": 0.0, "flow_cr": -551.0, "dq_pct": None,
                        "month": "2026-10-01", "prev_month": "2026-09-01"}


# --- matching ------------------------------------------------------------------------------------------------

def test_longest_name_wins(client):
    r = _match(client, "Bank of Baroda went up")
    assert [e["name"] for e in r["entities"]] == ["BANK OF BARODA"]  # not also the 'Baroda' fund
    r = _match(client, "Baroda BNP Paribas trimmed Bank of Baroda")
    assert {e["name"]: e["said"] for e in r["entities"]} == {
        "Baroda BNP Paribas Multi Asset Fund": ["Baroda BNP Paribas"], "BANK OF BARODA": ["Bank of Baroda"]}


def test_corrections_apply_before_matching(client):
    r = _match(client, "Canada Robeco and skinex")
    assert r["corrected"] == "Canara Robeco and SK Hynix"
    assert {"before": "Canada Robeco", "after": "Canara Robeco"} in r["corrections"]
    e = _ents(r)
    assert e["Canara Robeco Multi Asset Allocation Fund"]["card"]["no_data"] is True
    assert e["SK Hynix Inc"]["card"]["rows"][0]["status"] == "HOLD"
    assert _match(client, "nothing to see here")["entities"] == []


@pytest.mark.parametrize("text", ["Quant sold Reliance and bought Jio Platforms", "Jio Financial Services in Baroda BNP Paribas",
                                  "Bank of Baroda, gold and cash", "Canada Robeco SKHX"])
def test_match_agrees_with_the_video_pipeline(db, text):
    idx = annotate.entity_index(db, OCT, "Multi")
    live = {e["name"] for e in idx.match(text)["entities"]}
    fixed, _ = glossary.correct([Segment(0, text)], idx.glossary.corrections)
    assert live == {m.entity.name for m in glossary.find_mentions(fixed, idx.entities)}


def test_sample_lines_for_the_demo_button(client):
    s = client.get("/api/annotate/sample").json()
    assert s["month"] == "2026-10" and s["category"] == "Multi" and len(s["lines"]) > 200
    assert s["lines"][0] == {"t": 1.0, "text": s["lines"][0]["text"]} and s["lines"][0]["text"].startswith("Hello")


# --- CORS ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("origin", ["https://www.rupeevest.com", "https://rupeevest.com", "https://www.nseindia.com"])
def test_cors_allows_only_rupeevest_and_nse_on_annotate(client, origin):
    pre = {"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    assert client.options("/api/annotate/match", headers=pre).headers["access-control-allow-origin"] == origin
    assert "access-control-allow-origin" not in client.get("/api/meta", headers={"Origin": origin}).headers


def test_cors_refuses_other_sites(client):
    r = client.options("/api/annotate/sessions", headers={"Origin": "https://example.com", "Access-Control-Request-Method": "POST"})
    assert r.status_code == 400 and "access-control-allow-origin" not in r.headers


# --- sessions ------------------------------------------------------------------------------------------------

def _session(**over):
    s = {"title": "Multi Asset: Quant & DSP!", "month": "2026-10", "category": "Multi", "started_at": "2026-11-30T04:45:00Z",
         "source": "typed", "utterances": [
             {"t_seconds": 0, "text": "Quant sold Reliance", "page_url": "https://www.rupeevest.com/x", "page_title": "x", "entities": []}]}
    s.update(over)
    return s


def test_session_save_and_list(client, db):
    r = client.post("/api/annotate/sessions", json=_session())
    assert r.status_code == 200, r.text
    assert r.json()["id"] == "2026-11-30-1015-multi-asset-quant-dsp"  # 04:45 UTC = 10:15 IST
    again = client.post("/api/annotate/sessions", json=_session()).json()
    assert again["id"] == "2026-11-30-1015-multi-asset-quant-dsp-2"  # never overwrites
    saved = json.loads((config.SESSIONS_DIR / "2026-11-30-1015-multi-asset-quant-dsp.json").read_text())
    assert saved["utterances"][0]["text"] == "Quant sold Reliance" and saved["format"] == 1
    listed = client.get("/api/annotate/sessions").json()["sessions"]
    assert [x["id"] for x in listed] == [again["id"], r.json()["id"]] and listed[0]["posts_done"] is False


@pytest.mark.parametrize("bad", [
    {"title": ""}, {"month": "October"}, {"category": "../etc"}, {"utterances": []},
    {"utterances": [{"t_seconds": -1, "text": "x"}]},
    {"utterances": [{"t_seconds": 1, "text": "x", "page_url": "javascript:alert(1)"}]},
    {"utterances": [{"t_seconds": 1, "text": "x", "entities": [{"kind": "person", "name": "x"}]}]},
    {"source": "Bad Source!"},
])
def test_session_shape_is_checked(client, bad):
    r = client.post("/api/annotate/sessions", json=_session(**bad))
    assert r.status_code == 400, r.text
    assert "expected shape" in r.json()["detail"]
    assert not list(config.SESSIONS_DIR.glob("*.json")) if config.SESSIONS_DIR.exists() else True


def test_oversize_and_non_json_sessions_are_refused(client):
    big = _session(utterances=[{"t_seconds": i, "text": "x" * 3900} for i in range(600)])
    r = client.post("/api/annotate/sessions", json=big)
    assert r.status_code == 413
    r = client.post("/api/annotate/sessions", content=json.dumps(_session()), headers={"Content-Type": "text/plain"})
    assert r.status_code == 415  # an ordinary web form on another site can't send JSON
    assert not config.SESSIONS_DIR.exists() or not list(config.SESSIONS_DIR.glob("*.json"))


@pytest.mark.parametrize("bad_id", ["../x", "2026-11-30-1015-a/../../b", "2026-11-30-1015-A", "x.json", "2026-11-30-1015-"])
def test_session_ids_cannot_be_paths(db, bad_id):
    with pytest.raises(FileNotFoundError):
        annotate.session_path(bad_id)


# --- cards and posts -----------------------------------------------------------------------------------------

def _hit(client, text):
    return [{k: e[k] for k in ("kind", "name", "key", "said", "card")} for e in _match(client, text)["entities"]]


def _saved_session(client, texts, **over) -> Path:
    utts = [{"t_seconds": 30.0 * k, "text": tx, "page_url": "https://www.rupeevest.com/p", "page_title": "p",
             "entities": _hit(client, tx)} for k, tx in enumerate(texts)]
    r = client.post("/api/annotate/sessions", json=_session(utterances=utts, **over))
    assert r.status_code == 200, r.text
    return config.SESSIONS_DIR / f"{r.json()['id']}.json"


TALK = ["Welcome, today gold and silver fell 12.5%", "Quant sold Reliance completely", "and it is the best fund, buy it now",
        "Canada Robeco has no file yet", "Baroda BNP Paribas trimmed Bank of Baroda"]


def test_posts_make_one_card_per_named_fund_or_holding(client, db):
    res = posts.make_posts(_saved_session(client, TALK), db=db)
    names = [p.name for p in res.images]
    # title + Quant (fund) + Reliance + Baroda BNP Paribas (fund) + Bank of Baroda + closing; topics and the
    # Canara fund (no October file) get no card.
    assert names == ["01-title.png", "02-quant-multi-asset-allocation-fund.png", "03-reliance-industries-ltd.png",
                     "04-baroda-bnp-paribas-multi-asset-fund.png", "05-bank-of-baroda.png", "06-closing.png"]
    for p in res.images:
        with Image.open(p) as im:
            assert im.size == (1080, 1350) and im.format == "PNG"
    meta = json.loads((res.folder / "cards.json").read_text())
    rel = meta["slides"][1]
    assert rel["primary"]["fund"] == "Quant Multi Asset Allocation Fund"  # the fund being discussed when it was named
    assert rel["headline_fund_chosen_because"] == "the fund being discussed when it was named"
    assert any("Canara Robeco" in n for n in res.notes)


def test_posts_prompt_numbers_come_only_from_card_data(client, db):
    res = posts.make_posts(_saved_session(client, TALK), db=db)
    prompt = (res.folder / "prompt_for_claude.md").read_text()
    facts_block = prompt.split("FACTS (exact numbers; use only these)", 1)[1].split("CARD IMAGES", 1)[0]
    allowed = set()
    for k, i, st, wp, w, fl, dq in MART:
        allowed |= {f"{round(w / 1e6, 2):.2f}", f"{round(fl / 1e9, 1):,.1f}".lstrip("-")}
        if wp is not None:
            allowed.add(f"{round(wp / 1e6, 2):.2f}")
        if dq is not None:
            allowed.add(f"{round(dq / 1e4, 1):.1f}".lstrip("-"))
    allowed |= {"66,851", "66,079", "2026", "5"}  # AUM (₹ cr), the year, the 5% ADD/TRIM rule in the legend
    found = set(re.findall(r"\d[\d,]*(?:\.\d+)?", re.sub(r"## Slide \d+:", "", facts_block)))
    assert found and found <= allowed, found - allowed
    assert "12.5" not in facts_block and "[0:00] Welcome, today gold and silver fell 12.5%" in prompt  # speech stays speech
    assert "[1:30] Canara Robeco has no file yet" in prompt  # corrected text
    assert "Never compute new figures" in prompt and "NOT registered with SEBI" in prompt and "Compliance flags" in prompt
    assert "2:00 Bank of Baroda" not in prompt and "- 2:00 BANK OF BARODA first named" in prompt


def test_edited_session_numbers_never_reach_the_cards(client, db):
    path = _saved_session(client, TALK)
    data = json.loads(path.read_text())
    data["utterances"][1]["entities"][1]["card"]["rows"][0]["flow_cr"] = -9999.9  # someone edits the log
    path.write_text(json.dumps(data))
    res = posts.make_posts(path, db=db)
    assert "9999" not in (res.folder / "cards.json").read_text() and "9999" not in (res.folder / "facts.md").read_text()
    assert any("differ from what was shown live" in n for n in res.notes)


def test_check_posts_flags_numbers_not_in_the_facts(client, db):
    res = posts.make_posts(_saved_session(client, TALK), db=db)
    good = ("# Posts: x\n\n## Instagram caption\nQuant's Reliance weight went from 8.50% to 0.00%, sold ₹551.0 cr.\n"
            "Educational only, not investment advice.\n\n## Threads post\nWhat stood out?\n\n"
            "## YouTube chapters\n0:00 Intro\n0:30 Quant exits Reliance\n2:00 Baroda BNP Paribas trims Bank of Baroda\n\n"
            "## Compliance flags\n- 1:00 \"best fund, buy it now\". Risk: advice. Neutral: describe the move.\n")
    (res.folder / "posts.md").write_text(good)
    r = posts.check_posts(res.folder)
    assert r["ok"], r
    (res.folder / "posts.md").write_text(good.replace("sold ₹551.0 cr", "sold ₹600.5 cr, up 12.5%"))
    r = posts.check_posts(res.folder)
    assert not r["ok"] and set(r["untraced_numbers"]) == {"600.5 cr", "12.5%"}
    assert "600.5" in (res.folder / "checks.md").read_text()


def test_card_wording_prints_values_as_given():
    assert cards.pct(6.31) == "6.31%" and cards.pct(None) == "–"
    assert cards.flow_words(-551.0) == ("Sold", "₹551.0 cr") and cards.flow_words(421.7) == ("Bought", "₹421.7 cr")
    assert cards.signed_cr(-14.0) == "−₹14.0 cr" and cards.units(-25.0) == "-25.0%"
    assert cards.before_pct({"status": "NEW", "w_prev": None}) == "not held"


def test_committed_session_logs_are_valid():
    """Every session in content/sessions (the demo included) passes the same checks as a new one."""
    files = sorted((ROOT / "content" / "sessions").glob("*.json"))
    for f in files:
        assert annotate.SESSION_ID.match(f.stem), f.name
        annotate.load_session(f)


# --- styles on the website and the CLI --------------------------------------------------------------------------

@pytest.fixture
def style_file(tmp_path, monkeypatch):
    f = tmp_path / "post_style.yaml"
    monkeypatch.setattr(posts, "STYLE_FILE", f)
    return f


def test_posts_in_a_chosen_style_and_jpg(client, db, style_file):
    res = posts.make_posts(_saved_session(client, TALK), db=db, style="neon", fmt="jpg")
    assert [p.suffix for p in res.images] == [".jpg"] * 6
    with Image.open(res.images[2]) as im:
        assert im.size == (1080, 1350) and im.format == "JPEG"
    meta = json.loads((res.folder / "cards.json").read_text())
    assert meta["style"] == "neon" and meta["format"] == "jpg" and meta["slides"][1]["file"] == "03-reliance-industries-ltd.jpg"
    again = posts.make_posts(_saved_session(client, TALK), db=db)  # default style, png: old jpgs removed
    assert not list(again.folder.glob("*.jpg")) or again.folder != res.folder
    with pytest.raises(KeyError):
        posts.make_posts(_saved_session(client, TALK), db=db, style="nope")


def test_default_style_file(style_file):
    assert posts.default_style() == "midnight"  # no file yet
    posts.set_default_style("watercolour")
    assert posts.default_style() == "watercolour" and "default_style: watercolour" in style_file.read_text()
    style_file.write_text("default_style: comic-sans\n")
    assert posts.default_style() == "midnight"  # unknown value: safe default, never a crash
    with pytest.raises(KeyError):
        posts.set_default_style("comic-sans")


def test_styles_api_lists_and_sets_the_default(client, style_file):
    r = client.get("/api/annotate/styles").json()
    assert r["default"] == "midnight" and len(r["styles"]) == 12
    assert {"id", "name", "description", "best_for", "swatches", "fonts"} <= set(r["styles"][0])
    assert client.put("/api/annotate/styles/default", json={"style": "nope"}).status_code == 404
    assert client.put("/api/annotate/styles/default", json={"style": "pop"}).json() == {"default": "pop", "default_size": "portrait"}
    assert client.get("/api/annotate/styles").json()["default"] == "pop"
    assert client.put("/api/annotate/styles/default", content='{"style": "pop"}', headers={"Content-Type": "text/plain"}).status_code == 422


def test_render_and_export_a_session_in_any_style(client, db, style_file):
    sid = _saved_session(client, TALK).stem
    sl = client.get(f"/api/annotate/sessions/{sid}/slides").json()
    assert [p["kind"] for p in sl["pages"]] == ["title", "fund", "holding", "fund", "holding", "closing"]
    r = client.get(f"/api/annotate/sessions/{sid}/render/festive/3.jpg", params={"w": 270})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(r.content)) as im:
        assert im.size == (270, 338)
    r = client.get(f"/api/annotate/sessions/{sid}/render/pencil/1.png", params={"w": 1080})
    with Image.open(io.BytesIO(r.content)) as im:
        assert im.size == (1080, 1350) and im.format == "PNG"
    for bad in (f"/api/annotate/sessions/{sid}/render/pencil/7.png", f"/api/annotate/sessions/{sid}/render/nope/1.png",
                f"/api/annotate/sessions/{sid}/render/pencil/1.gif", f"/api/annotate/sessions/{sid}/render/pencil/1.png?w=999",
                "/api/annotate/sessions/not-a-session/slides"):
        assert client.get(bad).status_code == 404, bad
    z = client.get(f"/api/annotate/sessions/{sid}/export/riso.zip", params={"format": "jpg"})
    assert z.status_code == 200 and "attachment" in z.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert names == ["01-title.jpg", "02-quant-multi-asset-allocation-fund.jpg", "03-reliance-industries-ltd.jpg",
                     "04-baroda-bnp-paribas-multi-asset-fund.jpg", "05-bank-of-baroda.jpg", "06-closing.jpg"]
