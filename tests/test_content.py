"""Video content pipeline (nps content make/render): transcript parsing, caption fixes, mention index,
chapter and number checks, and the files `render` writes. No database or network needed."""

import json
from pathlib import Path

import pytest

from nps.content import checks, generate, glossary, pipeline, transcript
from nps.content.glossary import Entity, Glossary
from nps.content.transcript import Segment

GOLDEN = Path(__file__).parent / "golden" / "content" / "2026-10-multi-asset.youtube.txt"


# --- transcript ---------------------------------------------------------------------------------

def test_fmt_and_parse_time_round_trip():
    assert transcript.fmt_time(5) == "0:05"
    assert transcript.fmt_time(65) == "1:05"
    assert transcript.fmt_time(3723) == "1:02:03"
    assert transcript.parse_time("1:05") == 65
    assert transcript.parse_time("01:02:03") == 3723
    assert transcript.parse_time("00:01:05,500") == 65.5
    assert transcript.parse_time("00:01:05.500") == 65.5
    with pytest.raises(ValueError):
        transcript.parse_time("65")


def test_youtube_panel_drops_spoken_duration_and_joins_lines():
    segs = transcript.parse("0:01 1 second\nHello there\n1:05 1 minute, 5 seconds\nQuant bought\nsilver\n")
    assert segs == [Segment(1, "Hello there"), Segment(65, "Quant bought silver")]


def test_srt_and_vtt_cues_with_rolling_repeats():
    srt = "1\n00:00:01,000 --> 00:00:03,000\nGold fell\n\n2\n00:00:03,000 --> 00:00:05,000\nGold fell\n\n" \
          "3\n00:00:05,000 --> 00:00:07,000\n<c>Silver</c> too\n"
    assert transcript.parse(srt) == [Segment(1, "Gold fell"), Segment(5, "Silver too")]
    vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\nCash at 9%\n"
    assert transcript.parse(vtt) == [Segment(1, "Cash at 9%")]


def test_whisper_json_skips_empty_segments():
    data = {"segments": [{"start": 0.0, "text": " Hi "}, {"start": 2.5, "text": "  "}, {"start": 4, "text": "REITs"}]}
    assert transcript.parse(json.dumps(data)) == [Segment(0, "Hi"), Segment(4, "REITs")]


def test_golden_october_transcript_parses_whole_video():
    segs = transcript.load(GOLDEN)
    assert len(segs) > 200
    assert segs[0].start == 1 and segs[0].text.startswith("Hello, welcome to the MMR")
    assert transcript.fmt_time(segs[-1].start) == "36:53"
    assert all(b.start >= a.start for a, b in zip(segs, segs[1:]))
    assert transcript.as_timed_text(segs[:1]) == "[0:01] " + segs[0].text


def test_load_refuses_a_file_without_timestamps(tmp_path):
    p = tmp_path / "t.txt"
    p.write_text("no timestamps here\n")
    with pytest.raises(ValueError):
        transcript.load(p)


# --- glossary: corrections and mentions ---------------------------------------------------------

def test_corrections_longest_phrase_first_whole_words_only_and_logged():
    segs = [Segment(10, "Canada Robeco and Canada"), Segment(20, "Canadian investors"), Segment(30, "skinex rally")]
    fixed, log = glossary.correct(segs, {"Canada": "Canara", "Canada Robeco": "Canara Robeco", "skinex": "SK Hynix"})
    assert [s.text for s in fixed] == ["Canara Robeco and Canara", "Canadian investors", "SK Hynix rally"]
    assert log == [(10, "Canada Robeco", "Canara Robeco"), (10, "Canada", "Canara"), (30, "skinex", "SK Hynix")]


def test_shipped_glossary_fixes_october_caption_mistakes():
    gl = Glossary.load()
    assert gl.disclaimer, "every description needs the disclaimer"
    fixed, log = glossary.correct(transcript.load(GOLDEN), gl.corrections)
    text = " ".join(s.text for s in fixed)
    assert "Canara" in text and "Aisha Motors" not in text
    assert log, "the October captions contain known mistakes"


def test_clean_name_drops_legal_suffixes_and_brackets():
    assert glossary.clean_name("RELIANCE INDUSTRIES LTD.") == "reliance industries"
    assert glossary.clean_name("Larsen & Toubro Limited") == "larsen & toubro"
    assert glossary.clean_name("Quant Multi Asset Fund - Direct Plan - Growth") == "quant multi asset fund"
    assert glossary.clean_name("Eicher Motors (Royal Enfield) Ltd") == "eicher motors"


def _gl(**kw):
    return Glossary(corrections={}, topics=kw.get("topics", {}), aliases=kw.get("aliases", {}), disclaimer="d")


def test_build_entities_short_names_only_when_distinctive():
    funds = [{"scheme_key": "q", "display_name": "Quant Multi Asset Allocation Fund", "short_name": "Quant Multi Asset"}]
    ins = [{"instrument_id": 1, "name": "Zydus Lifesciences Ltd"}, {"instrument_id": 2, "name": "State Bank of India"},
           {"instrument_id": 3, "name": "Silver"}, {"instrument_id": 4, "name": "Zydus Lifesciences Limited"}]
    ents = glossary.build_entities(funds, ins, _gl(topics={"Silver": ["silver"]}, aliases={"SBI": "State Bank"}))
    by = {e.name: e for e in ents}
    assert "quant" in by["Quant Multi Asset Allocation Fund"].aliases
    assert by["Zydus Lifesciences Ltd"].ids == {1, 4}          # same company, two spellings -> one entity
    assert "zydus" in by["Zydus Lifesciences Ltd"].aliases     # distinctive first word
    assert "state" not in by["State Bank of India"].aliases    # common word: never alone
    assert "sbi" in by["State Bank of India"].aliases          # glossary alias
    assert "Silver" in by and by["Silver"].kind == "topic"     # a holding named "Silver" is left to the topic


def test_find_mentions_groups_stretches_and_matches_across_caption_lines():
    ents = [Entity("stock", "SK Hynix", aliases={"sk hynix"}), Entity("fund", "DSP", aliases={"dsp"}),
            Entity("topic", "Gold", aliases={"gold"})]
    segs = [Segment(0, "DSP added SK"), Segment(5, "Hynix again"), Segment(30, "dsp holds gold"),
            Segment(300, "back to DSP"), Segment(310, "goldman is not gold?")]
    ms = {m.entity.name: m for m in glossary.find_mentions(segs, ents)}
    assert ms["SK Hynix"].times == [0]                 # split across two caption lines
    assert ms["DSP"].times == [0, 300] and ms["DSP"].hits == 3
    assert ms["Gold"].times == [30, 310] and ms["Gold"].hits == 2   # 'goldman' does not count
    order = [m.entity.kind for m in glossary.find_mentions(segs, ents)]
    assert order == ["fund", "stock", "topic"]


# --- checks -------------------------------------------------------------------------------------

def test_fix_chapters_makes_a_valid_youtube_list():
    out, notes = checks.fix_chapters([
        {"start": "0:04", "title": "Intro"}, {"start": "0:08", "title": "Too close"},
        {"start": "5:00", "title": "Quant"}, {"start": "bad", "title": "x"},
        {"start": "50:00", "title": "Past the end"}, {"start": "2:00", "title": "DSP"}], duration_s=600)
    assert out == [(0.0, "Intro"), (120.0, "DSP"), (300.0, "Quant")]
    assert len(notes) == 4  # unreadable, too close, past the end, first moved to 0:00


def test_fix_chapters_adds_intro_and_warns_when_too_few():
    out, notes = checks.fix_chapters([{"start": "1:00", "title": "Only"}], duration_s=600)
    assert out == [(0.0, "Introduction"), (60.0, "Only")]
    assert any("at least 3" in n for n in notes)


def test_untraced_numbers_flags_only_numbers_with_units_or_decimals():
    known = checks.known_numbers("Silver 2.19% to 7.43%; AUM 1,234 cr", "cash at 9 percent")
    assert {"2.19", "7.43", "1234", "9"} <= known
    text = "Silver went from 2.19% to 7.43%, cash 9%, 5 funds in 2026, AUM 1,234 cr, gold 12.5%, 40 crore"
    assert checks.untraced_numbers(text, known) == ["12.5%", "40 crore"]
    assert checks._norm("7.40") == "7.4" and checks._norm("10") == "10"


# --- AI request and render ----------------------------------------------------------------------

def test_prompt_file_contains_schema_rules_and_data():
    msg = generate.build_user_message({"title": "T", "empty": ""}, "FACTS", "MENTIONS", "[0:01] hi")
    assert "- title: T" in msg and "empty" not in msg
    assert msg.index("FACTS") < msg.index("MENTIONS") < msg.index("[0:01] hi")
    txt = generate.prompt_file_text(msg)
    assert json.dumps(generate.SCHEMA, indent=1) in txt and txt.endswith(msg)
    assert set(generate.SCHEMA["required"]) >= {"titles", "thumbnail_text", "chapters", "compliance_flags"}


def _response(**over):
    r = {"titles": ["Fund managers bought silver before a 30% fall"], "thumbnail_text": ["SILVER AT THE TOP?"],
         "hook_summary": "Quant raised silver from 2.19% to 7.43%.", "description_intro": "Intro.",
         "chapters": [{"start": "0:00", "title": "Intro"}, {"start": "1:00", "title": "Quant"}, {"start": "2:00", "title": "DSP"}],
         "key_takeaways": ["Cash rose"], "shorts": [{"start": "1:00", "end": "1:40", "title": "Silver", "hook_en": "H",
                                                   "hook_hinglish": "Hg", "caption": "C", "why": "W"}],
         "on_screen_cards": [{"start": "1:00", "fund": "Quant", "headline": "Silver up", "lines": ["2.19% → 7.43%"]}],
         "x_thread": ["Watch: [VIDEO_LINK]", "x" * 300], "instagram_carousel": [{"headline": "H", "body": "B"}],
         "instagram_caption": "cap", "threads_post": "t", "linkedin_post": "See [VIDEO_LINK]", "hashtags": ["Mutual Funds"],
         "compliance_flags": [{"time": "28:02", "said": "total madness", "issue": "judgement", "suggest": "They bought after the fall"}]}
    r.update(over)
    return r


def _folder(tmp_path, response, wrap=False):
    f = tmp_path / "2026-10-test"
    f.mkdir()
    (f / "meta.json").write_text(json.dumps({"month": "2026-10-01", "duration_s": 300, "video_url": "https://youtu.be/x",
                                             "title": "Test", "mentions": [
                                                 {"kind": "fund", "name": "Quant", "times": [60, 200]},
                                                 {"kind": "topic", "name": "Silver", "times": [70]}]}))
    raw = json.dumps(response)
    (f / "response.json").write_text(f"```json\n{raw}\n```" if wrap else raw)
    (f / "facts.md").write_text("Silver 2.19% → 7.43%\n")
    (f / "transcript_corrected.txt").write_text("[0:01] a 30% fall\n")
    return f


def test_render_writes_every_file_and_checks(tmp_path):
    f = _folder(tmp_path, _response(), wrap=True)  # pasted reply wrapped in a code block is accepted
    notes = pipeline.render(f)
    assert notes == ["3 chapters (0 fixed)", "0 number(s) to verify", "1 compliance flag(s)"]
    for name in ["youtube.md", "chapters.txt", "shorts.md", "social.md", "on_screen_cards.json", "compliance.md",
                 "checks.md", "START_HERE.md"]:
        assert (f / name).exists(), name
    yt = (f / "youtube.md").read_text()
    assert "0:00 Intro\n1:00 Quant\n2:00 DSP" in yt
    assert "JUMP TO A FUND OR STOCK\nQuant: 1:00, 3:20" in yt
    assert "Silver: 1:10" not in yt                      # topics are not in the jump list
    assert "Disclaimer: " + Glossary.load().disclaimer in yt
    assert "#MutualFunds" in yt and "October 2026" in yt
    social = (f / "social.md").read_text()
    assert "https://youtu.be/x" in social and "[VIDEO_LINK]" not in social
    assert "X posts over 280 characters: 2" in (f / "checks.md").read_text()
    assert "total madness" in (f / "compliance.md").read_text()
    assert (f / "chapters.txt").read_text() == "0:00 Intro\n1:00 Quant\n2:00 DSP\n"


def test_render_flags_numbers_not_in_the_data(tmp_path):
    f = _folder(tmp_path, _response(hook_summary="Quant raised silver to 9.99%.", compliance_flags=[]))
    notes = pipeline.render(f)
    assert "1 number(s) to verify" in notes
    assert "- 9.99%" in (f / "checks.md").read_text()
    assert "Nothing flagged." in (f / "compliance.md").read_text()


def _desc(folder):
    return (folder / "youtube.md").read_text().split("```\n", 1)[1].rsplit("\n```", 1)[0]


def _set_mentions(folder, mentions):
    meta = json.loads((folder / "meta.json").read_text())
    meta["mentions"] = mentions
    (folder / "meta.json").write_text(json.dumps(meta))


def test_render_trims_jump_list_to_fit_youtube_limit(tmp_path):
    (tmp_path / "probe").mkdir()
    probe = _folder(tmp_path / "probe", _response())
    _set_mentions(probe, [])
    pipeline.render(probe)
    room = 400  # leave room for only part of the jump list
    pad = pipeline.YOUTUBE_DESCRIPTION_LIMIT - len(_desc(probe)) - room
    f = _folder(tmp_path, _response(description_intro="Intro." + "y" * pad))
    _set_mentions(f, [{"kind": "stock", "name": f"Stock number {i}", "times": [i * 10]} for i in range(200)])
    pipeline.render(f)
    desc = _desc(f)
    assert len(desc) <= pipeline.YOUTUBE_DESCRIPTION_LIMIT
    assert "Stock number 0:" in desc and "Stock number 199:" not in desc
    assert "OVER THE LIMIT" not in (f / "checks.md").read_text()


def test_render_warns_when_description_cannot_fit(tmp_path):
    f = _folder(tmp_path, _response(description_intro="y" * pipeline.YOUTUBE_DESCRIPTION_LIMIT))
    pipeline.render(f)
    assert "OVER THE LIMIT" in (f / "checks.md").read_text()


def test_slug():
    assert pipeline._slug("Multi Asset — October 2026!") == "multi-asset-october-2026"
    assert pipeline._slug("!!!") == "video"


def test_longest_name_wins_so_a_stock_is_not_also_a_fund_mention():
    gl = Glossary(corrections={}, topics={"Cash levels": ["cash"]}, aliases={}, disclaimer="")
    funds = [{"scheme_key": "MFBARODA:Small", "display_name": "Baroda BNP Paribas Small Cap Fund", "short_name": "Baroda BNP Paribas"},
             {"scheme_key": "MFNIPPON:Small", "display_name": "Nippon India Small Cap Fund", "short_name": "Nippon India"}]
    ins = [{"instrument_id": 1, "name": "BANK OF BARODA"}, {"instrument_id": 2, "name": "JIO FINANCIAL SERVICES LTD."},
           {"instrument_id": 3, "name": "JIO PLATFORMS LIMITED"}]
    ents = glossary.build_entities(funds, ins, gl)
    segs = [Segment(40, "Nippon India bought Bank of Baroda"), Segment(80, "and exited Jio Financial Services, kept cash"),
            Segment(200, "Baroda BNP Paribas added Jio Platforms")]
    found = {m.entity.name: m.times for m in glossary.find_mentions(segs, ents)}
    assert found["Baroda BNP Paribas Small Cap Fund"] == [200]   # not at 40 ("Bank of Baroda")
    assert found["BANK OF BARODA"] == [40]
    assert found["JIO FINANCIAL SERVICES LTD."] == [80] and found["JIO PLATFORMS LIMITED"] == [200]
    assert found["Cash levels"] == [80]
