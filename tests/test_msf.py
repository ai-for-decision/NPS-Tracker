from types import SimpleNamespace as V

import pytest

from nps.sources import npst_msf as M


@pytest.mark.parametrize("band,cat", [("90%-100%", "Equity-oriented (min equity ≥ 80%)"), ("0%-25%", "Debt-oriented (max equity ≤ 25%)"),
                                      ("0%-100%", "Flexible (0–100% equity)"), ("40%-65%", "Hybrid"), ("-", "Unknown band")])
def test_category(band, cat):
    assert M.category(band)[0] == cat


def _v(code, label, pf="UTI", name=""):
    return V(code=code, short_label=label, published_name=name, short_name=pf, pf_name=f"{pf} Pension Fund")


def test_tier_suffix_disambiguates():
    vs = [_v("SM002019", "Scheme Wealth Builder E-I"), _v("SM002020", "Scheme Wealth Builder E-II")]
    assert M.match_variant(M.MsfRow("UTI", "Scheme Wealth Builder E-II", "", "", "", "", ""), vs) == ["SM002020"]
    assert M.match_variant(M.MsfRow("UTI", "Scheme Wealth Builder E-I", "", "", "", "", ""), vs) == ["SM002019"]


def test_joined_words_and_unlabelled_names():
    assert M.match_variant(M.MsfRow("ICICI", "NPS My Family - I", "", "", "", "", ""), [_v("SM007011", "NPS MyFamily - I", "ICICI")]) == ["SM007011"]
    kotak = _v("SM005026", None, "Kotak", "NPS TRUST A/C-KOTAK MAHINDRA PENSION FUND - ATMANIRBHAR BALANCED FUND - TIER I")
    assert M.match_variant(M.MsfRow("Kotak", "ATMANIRBHAR FUND", "", "", "", "", ""), [kotak]) == ["SM005026"]
    assert M.match_variant(M.MsfRow("LIC", "ATMANIRBHAR FUND", "", "", "", "", ""), [kotak]) == []  # other PF never matches
