from decimal import Decimal as D

from nps.compute.overlap import Holding, metrics, overlap


def H(i, w, isin=True, t="equity"):
    return Holding(i, f"S{i}", f"INE00000{i:04d}" if isin else None, t, D(w))


def test_overlap_sums_min_weights_of_common_securities_only():
    a = [H(1, "10"), H(2, "5"), H(3, "2"), H(90, "3", isin=False, t="treps_repo")]
    b = [H(1, "4"), H(2, "8"), H(4, "6"), H(90, "1", isin=False, t="treps_repo")]
    r = overlap(a, b)
    assert r["overlap_w"] == D("9")  # min(10,4) + min(5,8); TREPS excluded
    assert (r["common"], r["only_a"], r["only_b"]) == (2, 1, 1)
    assert r["jaccard"] == D(2) / D(4)
    assert [x["instrument_id"] for x in r["common_rows"]] == [2, 1]  # by min weight


def test_identical_portfolios_overlap_fully():
    a = [H(1, "60"), H(2, "40")]
    assert overlap(a, a)["overlap_w"] == D("100")


def test_metrics():
    hs = [H(i, w) for i, w in enumerate(["20", "10", "10", "10", "10", "10", "5", "5", "5", "5", "5"], 1)] + [H(99, "5", isin=False, t="cash_nca")]
    m = metrics(hs, buys=D("30"), sells=D("50"), aum=D("1100"), aum_prev=D("900"))
    assert m["holdings"] == 11 and m["top10_w"] == D("90") and m["cash_w"] == D("5")
    assert m["hhi"] == D(400 + 5 * 100 + 5 * 25)
    assert m["turnover"] == D("3")  # min(30, 50) / avg(1100, 900) x 100
