from datetime import date, timedelta

import pytest

from nps.compute import returns as R


def series(points, link=None):
    pts = sorted(points)
    return R.Series([d for d, _ in pts], [v for _, v in pts], link)


def test_add_months_clips_to_month_end():
    assert R.add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)
    assert R.add_months(date(2024, 2, 29), -12) == date(2023, 2, 28)
    assert R.add_months(date(2026, 1, 15), -3) == date(2025, 10, 15)


def test_absolute_and_cagr():
    assert R.compute_return(10_000_000, 11_000_000, "1Y", date(2025, 1, 1), date(2026, 1, 1)) == (10_000_000, "abs")
    # 3 years without a leap day = 1095 days: 1.331^(365/1095) - 1 = exactly 10%
    assert R.compute_return(10_000_000, 13_310_000, "3Y", date(2021, 6, 1), date(2024, 5, 31)) == (10_000_000, "cagr")


def test_cagr_uses_actual_days_like_nps_trust():
    # NPS Trust, SBI E Tier I GS, 3Y as on 20 Nov 2026 = 9.69% (start 44.7959 on 20 Nov 2023, end 59.1317)
    r, m = R.compute_return(44_795_900, 59_131_700, "3Y", date(2023, 11, 20), date(2026, 11, 20))
    assert m == "cagr" and R.display_pct(r) == "9.69"


def test_si_uses_days():
    r, m = R.compute_return(10_000_000, 11_000_000, "SI", date(2025, 6, 1), date(2026, 1, 1))
    assert m == "abs" and r == 10_000_000
    r, m = R.compute_return(10_000_000, 12_100_000, "SI", date(2024, 1, 1), date(2025, 12, 31))  # 730 days
    assert m == "cagr" and r == 10_000_000


def test_start_falls_back_to_previous_nav_within_10_days():
    s = series([(date(2025, 11, 14), 10_000_000), (date(2026, 11, 20), 11_000_000)])
    row = R.period_row(s, "1Y", date(2026, 11, 20), 11_000_000)  # target 2025-11-20, NAV 6 days earlier
    assert row["start_date"] == date(2025, 11, 14) and row["ret_e6"] == 10_000_000


def test_no_estimate_when_history_too_short_or_gap_too_big():
    s = series([(date(2025, 11, 1), 10_000_000), (date(2026, 11, 20), 11_000_000)])
    assert R.period_row(s, "1Y", date(2026, 11, 20), 11_000_000)["ret_e6"] is None  # 19-day gap
    assert R.period_row(s, "3Y", date(2026, 11, 20), 11_000_000)["note"] == "not enough history"


def test_1d_and_link_flag():
    d0 = date(2026, 3, 31)
    s = series([(d0, 10_000_000), (d0 + timedelta(days=1), 10_100_000), (d0 + timedelta(days=2), 10_201_000)],
               link=d0 + timedelta(days=1))
    row = R.period_row(s, "1D", d0 + timedelta(days=2), 10_201_000)
    assert row["ret_e6"] == 1_000_000 and not row["uses_link"]
    row = R.period_row(s, "SI", d0 + timedelta(days=2), 10_201_000)
    assert row["uses_link"]


def test_ranks_share_ties_and_skip_stale():
    end = date(2026, 11, 20)
    mk = lambda a, b: series([(date(2025, 11, 20), a), (end, b)])
    ser = {"A": mk(10, 12), "B": mk(10, 12), "C": mk(10, 11),
           "D": series([(date(2025, 11, 5), 10), (date(2026, 11, 10), 20)])}
    cats = {k: "SCHEME E - TIER I POP" for k in ser}
    rows = {(r["code"], r["period"]): r for r in R.compute_as_of(ser, cats, end)}
    assert (rows[("A", "1Y")]["rank"], rows[("B", "1Y")]["rank"], rows[("C", "1Y")]["rank"]) == (1, 1, 3)
    assert rows[("A", "1Y")]["rank_of"] == 3
    assert "rank" not in rows[("D", "1Y")] and rows[("D", "1Y")]["note"].startswith("latest NAV is")


@pytest.mark.parametrize("p,expected", [("1W", date(2026, 11, 13)), ("YTD", date(2025, 12, 31)),
                                        ("6M", date(2026, 5, 20)), ("10Y", date(2016, 11, 20))])
def test_target_dates(p, expected):
    assert R.target_date(date(2026, 11, 20), p) == expected


def test_si_starts_at_published_inception_date():
    # NAV flat at 10 from 5 May; NPS Trust's inception is 15 May -> SI starts there, not at the first row
    s = series([(date(2009, 5, 5), 10_000_000), (date(2009, 5, 15), 10_000_000), (date(2009, 5, 18), 10_050_000),
                (date(2026, 11, 20), 59_131_700)])
    s.inception = date(2009, 5, 15)
    row = R.period_row(s, "SI", date(2026, 11, 20), 59_131_700)
    assert row["start_date"] == date(2009, 5, 15) and row["note"] is None
    s.inception = None
    row = R.period_row(s, "SI", date(2026, 11, 20), 59_131_700)
    assert row["start_date"] == date(2009, 5, 5) and row["note"].startswith("from first NAV")


@pytest.mark.parametrize("e6,shown", [(7_254_964, "7.25"), (6_594_955, "6.59"), (7_255_000, "7.26"),
                                      (-410_000, "-0.41"), (None, None)])
def test_display_rounds_once_half_up(e6, shown):
    # 7.254964% and 6.594955% are the two NPS Trust cases that double rounding got wrong
    assert R.display_pct(e6) == shown
