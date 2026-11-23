"""Starting URLs for every data source (CLAUDE.md section 3).

These are only entry points for `nps doctor` and for M2 discovery. Adapters must
discover file links from these pages by pattern; never hardcode file URLs.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    url: str | None  # None = not yet discovered
    kind: str  # nav | pf | market | reference
    note: str = ""


SOURCES: list[Source] = [
    Source("nav_daily", "NPS Trust NAV (daily, all schemes)", "https://npstrust.org.in/nav-report-excel", "nav"),
    Source("nav_history", "NPS Trust NAV (scheme-wise history)", "https://npstrust.org.in/scheme-wise-nav-report-excel", "nav"),
    Source("npst_scheme_return", "NPS Trust monthly scheme PDFs", "https://npstrust.org.in/archive/scheme-return", "nav"),
    Source("npst_disclosures", "NPS Trust PF portfolio links", "https://npstrust.org.in/disclosures", "pf"),
    Source("sbi", "SBI Pension Funds", "https://www.sbipensionfunds.co.in/disclosures/portfolio-details/", "pf"),
    Source("lic", "LIC Pension Fund", "https://www.licpensionfund.in/index.php?option=com_content&view=article&id=72", "pf"),
    Source("uti", "UTI Retirement Solutions", "https://www.utipension.com/retirement-solutions?ID=3", "pf"),
    Source("hdfc", "HDFC Pension Fund", "https://www.hdfcpension.com/public-disclosures/", "pf"),
    Source("icici", "ICICI Prudential Pension Fund", "https://www.icicipension.in/", "pf"),
    Source("kotak", "Kotak Pension Fund", "https://www.kotakpensionfund.com/Kotak/Portfolio", "pf"),
    Source("aditya_birla", "Aditya Birla Sun Life Pension", "https://pensionfund.adityabirlacapital.com/Public_Disclosure.aspx", "pf"),
    Source("tata", "Tata Pension Fund", "https://tatapensionfund.com/public-disclosure-and-nav", "pf"),
    Source("axis", "Axis Pension Fund", "https://axispensionfund.com/public-disclosures/portfolio-details", "pf"),
    Source("dsp", "DSP Pension Fund", "https://www.dsppension.com/public-disclosures", "pf"),
    Source("max_life", "Max Life Pension Fund", None, "pf", "Not linked on NPS Trust; to be found in M2"),
    Source("nse", "NSE (bhavcopy, index pages)", "https://www.nseindia.com/", "market"),
    Source("nse_archives", "NSE archives (bhavcopy files)", "https://nsearchives.nseindia.com/", "market"),
    Source("amfi", "AMFI (market-cap classification)", "https://www.amfiindia.com/", "reference",
           "Old categorisation-of-stocks link returns 404; locate the half-yearly list in M2"),
]
