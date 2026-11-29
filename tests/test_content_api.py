"""Content studio API (/api/content): make a run from pasted text, paste Claude's reply, edit the word list.
Uses an empty database and a temporary output folder; no network, no Claude API."""

import json

import pytest
from fastapi.testclient import TestClient

from nps.api.app import create_app
from nps.content import generate, glossary, pipeline
from nps.db import DB

REPLY = {
    "titles": ["Quant raised silver | Oct 2026"], "thumbnail_text": ["Silver up"], "hook_summary": "Hook.",
    "chapters": [{"start": "0:00", "title": "Intro"}, {"start": "2:24", "title": "Quant"}, {"start": "16:33", "title": "DSP"}],
    "description_intro": "Intro.", "key_takeaways": ["One"],
    "shorts": [{"start": "1:18", "end": "2:24", "title": "Story", "hook_en": "Hook", "hook_hinglish": "Hook hi",
                "caption": "Cap", "why": "Why"}],
    "on_screen_cards": [], "x_thread": ["Post one [VIDEO_LINK]"], "instagram_carousel": [{"headline": "H", "body": "B"}],
    "instagram_caption": "IG", "threads_post": "Th?", "linkedin_post": "LI [VIDEO_LINK]", "hashtags": ["MutualFunds"],
    "compliance_flags": [{"time": "28:02", "said": "x", "issue": "y", "suggest": "z"}],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "CONTENT_DIR", tmp_path / "content")
    g = tmp_path / "glossary.yaml"
    g.write_text(glossary.GLOSSARY_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(glossary, "GLOSSARY_PATH", g)
    monkeypatch.setattr(generate, "has_credentials", lambda: False)
    db = DB(f"sqlite:///{tmp_path / 't.db'}")
    return TestClient(create_app(lambda: db))


def _make(client, **over):
    s = client.get("/api/content/sample").json()
    body = {"transcript": s["transcript"], "source_name": s["source_name"], "month": s["month"],
            "category": s["category"], "title": s["title"], "video_url": s["video_url"], **over}
    return client.post("/api/content/runs", json=body)


def test_options_and_sample(client):
    o = client.get("/api/content/options").json()
    assert o["ai_ready"] is False and o["sample_available"] is True and o["categories"] == []
    s = client.get("/api/content/sample").json()
    assert s["transcript"].startswith("0:01") and s["month"] == "2026-10-01"


def test_make_waits_for_reply_then_builds_outputs(client):
    r = _make(client)
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["id"] == "2026-10-multi-asset-october-2026" and run["status"] == "waiting" and run["result"] is None
    assert run["duration"] == "36:58"
    assert "Paste everything below this line into Claude" in run["prompt"]
    assert '"Canada" → "Canara"' in run["corrections_md"]
    assert [x["id"] for x in client.get("/api/content/runs").json()["runs"]] == [run["id"]]

    bad = client.post(f"/api/content/runs/{run['id']}/reply", json={"reply": "Sorry, I can't help with that."})
    assert bad.status_code == 400 and "no JSON found" in bad.json()["detail"]
    cut = client.post(f"/api/content/runs/{run['id']}/reply", json={"reply": '{"titles": ["a"], "chapters": ['})
    assert cut.status_code == 400 and "cut off" in cut.json()["detail"]

    pasted = "Here you go:\n```json\n" + json.dumps(REPLY) + "\n```\nLet me know!"
    ok = client.post(f"/api/content/runs/{run['id']}/reply", json={"reply": pasted})
    assert ok.status_code == 200, ok.text
    res = ok.json()["result"]
    assert ok.json()["status"] == "ready"
    assert res["chapters"][0] == {"start": "0:00", "title": "Intro"}
    assert res["x_thread"] == ["Post one https://youtu.be/vfI4P8kC294"]
    assert res["linkedin_post"] == "LI https://youtu.be/vfI4P8kC294"
    assert "CHAPTERS\n0:00 Intro\n2:24 Quant\n16:33 DSP" in res["description"]
    assert "Disclaimer:" in res["description"] and res["checks"]["description_chars"] == len(res["description"])

    # Making the same video again starts the AI step afresh.
    again = _make(client).json()
    assert again["status"] == "waiting" and again["result"] is None


def test_make_rejects_text_without_timestamps(client):
    r = _make(client, transcript="just some words, no times")
    assert r.status_code == 400 and "No timed lines" in r.json()["detail"]


@pytest.mark.parametrize("bad_id", ["..", "2026-10-x/../../etc", "nope", "2026-10-does-not-exist"])
def test_run_ids_cannot_escape_the_content_folder(client, bad_id):
    assert client.get(f"/api/content/runs/{bad_id}").status_code == 404


def test_glossary_edit_is_validated_before_saving(client):
    text = client.get("/api/content/glossary").json()["text"]
    assert "corrections:" in text
    assert client.put("/api/content/glossary", json={"text": "corrections: [a, b"}).status_code == 400
    assert client.put("/api/content/glossary", json={"text": "corrections:\n  - not a mapping\n"}).status_code == 400
    assert glossary.GLOSSARY_PATH.read_text(encoding="utf-8") == text  # unchanged after refusals
    new = text.replace("corrections:\n", "corrections:\n  Nippon Indya: Nippon India\n", 1)
    assert client.put("/api/content/glossary", json={"text": new}).status_code == 200
    assert glossary.Glossary.load(glossary.GLOSSARY_PATH).corrections["Nippon Indya"] == "Nippon India"
