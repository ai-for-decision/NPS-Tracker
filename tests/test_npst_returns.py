from datetime import date
from decimal import Decimal

import pytest

from nps.sources import npst_returns as R

# Real response for category 882 (SCHEME E - TIER I GS), wyear=inception, fetched 24 Nov 2026.
INCEPTION = """[{"name":"AXIS","y":10.63},{"name":"BIRLA","y":12.42},{"name":"DSP","y":10.82},{"name":"HDFC","y":13.97},{"name":"ICICI","y":12.46},{"name":"KOTAK","y":11.9},{"name":"LIC","y":12.38},{"name":"SBI","y":10.67},{"name":"TATA","y":13.28},{"name":"UTI","y":12.25}]###<div class="dateinception">
							<table>
								<tr>
									<td>Inception Date</td><td>21 Oct 2022</td><td>09 May 2017</td><td>26 Dec 2023</td><td>01 Aug 2013</td><td>18 May 2009</td><td>15 May 2009</td><td>23 Jul 2013</td><td>15 May 2009</td><td>19 Aug 2022</td><td>21 May 2009</td></tr>
							</table>
						</div>"""
ONE_YEAR = '[{"name":"AXIS","y":-0.41},{"name":"SBI","y":1.01},{"name":"Benchmark","y":0.67}]###'


def test_parse_inception():
    items = R.parse(INCEPTION, "inception")
    assert len(items) == 10
    sbi = next(i for i in items if i.pf_label == "SBI")
    assert sbi.value == Decimal("10.67") and sbi.inception == date(2009, 5, 15)
    assert items[0].inception == date(2022, 10, 21)


def test_parse_period_drops_benchmark():
    items = R.parse(ONE_YEAR, "1")
    assert [(i.pf_label, i.value) for i in items] == [("AXIS", Decimal("-0.41")), ("SBI", Decimal("1.01"))]


def test_parse_rejects_misaligned_dates():
    with pytest.raises(R.LayoutChanged):
        R.parse(INCEPTION.replace("<td>21 Oct 2022</td>", ""), "inception")


def test_pf_matching():
    assert R.pf_matches("BIRLA", "Aditya Birla", "Aditya Birla Sunlife Pension Fund management Limited")
    assert R.pf_matches("SBI", "SBI", "SBI Pension Funds Pvt. Ltd.")
    assert not R.pf_matches("SBI", "LIC", "LIC Pension Fund Ltd.")
