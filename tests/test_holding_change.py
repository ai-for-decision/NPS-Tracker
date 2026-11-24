"""Rules C2-C5 on hand-checkable examples."""

from datetime import date
from decimal import Decimal as D

import pytest

from nps.compute.holding_change import Month, Pos, change_row, prev_month

K = (1, "long")
SEP, OCT = date(2026, 9, 1), date(2026, 10, 1)


def mk(month, as_of, aum, pos):
    return Month(month, as_of, D(aum), pos)


def prev(q, v, aum="1000000"):
    return mk(SEP, date(2026, 9, 30), aum, {K: Pos(D(q), D(v), 1, 10)} if q is not None else {})


def cur(q, v, aum="1100000"):
    return mk(OCT, date(2026, 10, 30), aum, {K: Pos(D(q), D(v), 2, 11)} if q is not None else {})


def test_flow_and_price_effect_add_up_to_value_change():
    # 100 sh @ 50 -> 120 sh @ 55: flow = 20 x 55 = 1100; price effect = 100 x 5 = 500; ΔV = 6600 - 5000 = 1600
    r = change_row(K, cur(120, 6600), prev(100, 5000), False, D("0.02"), None, None)
    assert r["flow_paise"] == 110_000 and r["price_effect_paise"] == 50_000
    assert r["flow_paise"] + r["price_effect_paise"] == r["v_paise"] - r["v_prev_paise"]
    assert r["status"] == "ADD" and r["dq_pct_e4"] == 200_000  # +20.0000%
    assert r["price_e4"] == 550_000 and r["price_prev_e4"] == 500_000


def test_passive_and_active_weight():
    # w_prev = 5000/1e6 = 0.5%; r_i = 10%; r_p = 2% -> passive = 0.5 x 1.1 / 1.02 = 0.539216%
    r = change_row(K, cur(120, 6600), prev(100, 5000), False, D("0.02"), None, None)
    assert r["passive_w_e6"] == 539_216
    assert r["w_e6"] == 600_000  # 6600 / 1.1e6 = 0.6%
    assert r["active_dw_e6"] == 600_000 - 539_216


@pytest.mark.parametrize("q_new,status", [(104, "HOLD"), (96, "HOLD"), (105, "ADD"), (95, "TRIM"), (0, "EXIT")])
def test_status_thresholds(q_new, status):
    v_new = q_new * 50
    c = cur(q_new, v_new) if q_new else cur(None, 0)
    r = change_row(K, c, prev(100, 5000), False, D("0"), D("50") if not q_new else None, None)
    assert r["status"] == status


def test_new_and_reentry():
    assert change_row(K, cur(10, 500), prev(None, 0), False, D(0), None, None)["status"] == "NEW"
    assert change_row(K, cur(10, 500), prev(None, 0), True, D(0), None, None)["status"] == "REENTRY"
    r = change_row(K, cur(10, 500), prev(None, 0), False, D(0), None, None)
    assert r["flow_paise"] == 50_000 and r["price_effect_paise"] == 0 and r["dq_pct_e4"] is None


def test_exit_uses_other_pf_price_else_estimated():
    r = change_row(K, cur(None, 0), prev(100, 5000), False, D(0), D("48"), None)
    assert (r["price_source"], r["estimated"], r["flow_paise"]) == ("other_pf", False, -480_000)
    assert r["price_effect_paise"] == -20_000  # 100 x (48 - 50)
    r = change_row(K, cur(None, 0), prev(100, 5000), False, D(0), None, None)
    assert (r["price_source"], r["estimated"], r["flow_paise"], r["price_effect_paise"]) == ("estimated_prev", True, -500_000, 0)


def test_minimum_base_rule():
    # previous weight 0.01% (< 0.05%): no % change shown, flagged
    r = change_row(K, cur(1000, 50000), prev(2, 100), False, D(0), None, None)
    assert r["negligible_base"] and r["dq_pct_e4"] is None and r["status"] == "ADD"
    # previous shares 0.5% of current (< 1%) but weight above 0.05%
    r = change_row(K, cur(100000, 5_000_000, aum="9000000"), prev(400, 20000, aum="1000000"), False, D(0), None, None)
    assert r["negligible_base"] and r["dq_pct_e4"] is None


def test_cash_lines_have_no_quantity_status():
    c = mk(OCT, date(2026, 10, 30), "1000", {K: Pos(None, D(10), 2, 50)})
    p = mk(SEP, date(2026, 9, 30), "1000", {K: Pos(None, D(5), 1, 49)})
    r = change_row(K, c, p, False, D(0), None, None)
    assert r["status"] == "NA" and r.get("flow_paise") is None


def test_split_adjusts_previous_quantity():
    # 1:2 split: 100 sh @ 50 -> 200 sh @ 25 is a HOLD with zero flow, not a +100% ADD
    r = change_row(K, cur(200, 5000), prev(100, 5000), False, D(0), None, D(200))
    assert r["status"] == "HOLD" and r["flow_paise"] == 0 and r["dq_e3"] == 0


def test_no_previous_month_loaded():
    r = change_row(K, cur(10, 500), None, False, None, None, None)
    assert r["notes"] == "previous month not loaded" and r["price_e4"] == 500_000


def test_prev_month():
    assert prev_month(date(2026, 1, 1)) == date(2025, 12, 1) and prev_month(OCT) == SEP


def test_previous_month_not_loaded_is_never_called_new():
    # first loaded month, or a gap: no comparison is possible, so status is NA, not NEW / HOLD
    for held_before in (False, True):
        r = change_row(K, cur(10, 500), None, held_before, D(0), None, None)
        assert r["status"] == "NA" and r["notes"] == "previous month not loaded"
        assert r["flow_paise"] is None



def test_quantity_missing_in_one_month_is_na_not_a_guess():
    no_q_now = mk(OCT, date(2026, 10, 30), "1100000", {K: Pos(None, D(500), 2, 11)})
    no_q_before = mk(SEP, date(2026, 9, 30), "1000000", {K: Pos(None, D(400), 1, 10)})
    r = change_row(K, no_q_now, prev(100, 5000), False, D(0), None, None)
    assert r["status"] == "NA" and r["notes"] == "quantity not disclosed in one of the two months" and r["flow_paise"] is None
    r = change_row(K, cur(10, 500), no_q_before, True, D(0), None, None)
    assert r["status"] == "NA" and r["flow_paise"] is None
