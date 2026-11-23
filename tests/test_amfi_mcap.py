from datetime import date
from pathlib import Path

from nps.sources import amfi_mcap

F = Path(__file__).parent / "golden" / "amfi" / "mcap_30jun2026.xlsx"


def test_parse_real_list():
    period, rows = amfi_mcap.parse(F.read_bytes())
    assert period == date(2026, 6, 30)
    by = {r["isin"]: r for r in rows}
    assert by["INE002A01018"]["rank"] == 1 and by["INE002A01018"]["category"] == "Large Cap"
    cats = [r["category"] for r in sorted(rows, key=lambda r: r["rank"])]
    # SEBI definition: ranks 1-100 large, 101-250 mid, 251+ small
    assert set(cats[:100]) == {"Large Cap"} and set(cats[100:250]) == {"Mid Cap"} and set(cats[250:]) == {"Small Cap"}
    assert len(rows) > 5000
