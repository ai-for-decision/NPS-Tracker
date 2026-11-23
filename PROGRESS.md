# Progress

## 2026-11-24: M0 Setup

**Changed**
- Installed in user space: uv 0.13.9, Python 3.12.16 (via uv), Node 22.23.5 (official tarball, SHA-256 checked) in `~/.local/opt/node`, linked into `~/.local/bin`.
- Repo scaffolded per CLAUDE.md §10, `git init`.
- `nps/config.py` (paths, `DATABASE_URL`, politeness), `nps/http.py` (polite client: 2 s/host, retries with backoff, robots.txt, conditional GET, OS trust store for TLS).
- `nps/db.py` + Alembic migration `0001`: `app_user` (seeded id=1 'local'), `watchlist`, `watchlist_item`, `saved_screen`, `portfolio`, `alert_subscription`, `run_log`. SQLite in WAL mode.
- `nps` CLI with `doctor` working; other commands are stubs that name their milestone.
- `nps doctor`: tools, folders, DB (applies migrations), and reachability of 18 sources. Writes `reports/doctor_<date>.html` and a line in `reports/runs.log`.

**Verified**
- `uv run pytest`: 10 passed (rate limit, retries, robots, conditional GET, DB migration idempotent + WAL + seed, source classification incl. bot walls, HTML escaping).
- `nps doctor` (live): 23 ok, 2 warnings, 5 failed.
  - ❌ HDFC: HTTP 403 even for robots.txt (site blocks automated clients).
  - ❌ Kotak: redirected to a Radware bot-protection challenge (validate.perfdrive.com). Not bypassed.
  - ❌ Tata: HTTP 502 (server error on their side; recheck later).
  - ❌ NSE www + archives: connection dropped / timed out for our client.
  - ⚠️ NPS Trust scheme-wise NAV history: empty page on GET (likely needs a form POST; M1).
  - ⚠️ Max Life: URL not yet known (M2).
- Fixed during M0: LIC TLS failure (incomplete cert chain → use OS trust store, verification still on); AMFI old link 404 (homepage OK, list to be located in M2); Axis www redirect no longer flagged; redirect query strings stripped from reports (Kotak's contained the public IP).

**Next**
- Gate M0: operator reviews the doctor report.
- M1: NAV scraper + backfill; M2 recon in parallel. Decide price source if NSE stays unreachable.

## 2026-11-24: M1 NAV slice (in progress → gate)

**Changed**
- NPS Trust NAV source: discovery from the "Returns under NPS" page; daily all-schemes file; scheme-wise history (params from the site's own JS). Notes in `sources/npst.yaml`.
- Raw store (`data/raw/<source>/<yyyy-mm>/<sha256>.<ext>`, `raw_file` + `fetch_log`), quarantine table, NAV conflicts recorded never overwritten.
- Schema 0002/0003: pension_fund, scheme (portfolio), variant (NAV series: POP/GS/DIRECT), variant_link (joined history as NPS Trust publishes it), nav_daily (integer NAV × 1e6), mart_variant_return, variant_inception.
- Returns 1D–10Y, YTD, SI and category ranks (+ rank change vs one month earlier). Convention = NPS Trust's: ≤1Y absolute, >1Y CAGR on actual days; SI from NPS Trust's published inception date.
- API: /api/screener, /api/meta, /api/screens (saved_screen via current_user()). Web: Next.js static export served by `nps serve` on :8000.
- Screener F1: facet chips with counts, search (/), sort any column, URL state, rank + rank change, 1Y sparkline, light/dark, dense/comfortable, j/k/c keys, compare tray.
- CLI: `nps run daily`, `nps run backfill [--from YYYY-MM] [--code ...]`, `nps verify` (returns vs NPS Trust), `nps serve`, `nps status`.

**Verified**
- Backfill: 223 history files, 260,200 NAV rows (2008-04-01 → 2026-11-20), 0 quarantined, 0 conflicts, 103 joined series.
- Comparison with NPS Trust's published returns (911 figures, both as on 20 Nov 2026): first run 783 match. Causes found and fixed: (1) SI must start at NPS Trust's published inception date (204/204 SI match offline after fix); (2) double rounding (stored 4 dp then rounded to 2 dp) caused 2 off-by-0.01 cases.
- Screener in browser: filtering 263 rows ≈ 11 ms; URL state round-trips.

**Known gaps (reported, not filled)**
- POP codes: NPS Trust history download has no POP NAVs for 1 Apr–19 Nov 2026 → 1D–6M show "—" for POP until the daily file has collected them; DSP/Axis monthly files carry month-end POP NAVs (cross-check in M3).
- ~40 codes not in NPS Trust's scheme list (closed/fund-specific schemes): shown, ranked within their own label, SI from first NAV.

## 2026-11-24: M2 source recon

| PF | Status | How |
|---|---|---|
| LIC | ✅ | static HTML, paginated, one XLSX per scheme, month inside file |
| Aditya Birla | ✅ | static HTML, one XLSX per month, sheet per scheme |
| ICICI | ✅ | JSON API by month → 15-min S3 link, XLS, sheet per scheme |
| DSP | ✅ | one POST returns links, XLSX per month |
| Axis | ✅ | WordPress JSON API, XLSX per month |
| Tata | ⚠️ | page renders but document API is encrypted and currently 404 |
| SBI | ❌ | browser-fingerprint bot check |
| UTI | ❌ | Radware bot page |
| Kotak | ❌ | Radware bot manager (rarely lets a request through) |
| HDFC | ❌ | 403 for everything incl. robots.txt |
| Max Life | — | cert expired; likely merged into Axis (to confirm) |

Latest E Tier I files fetched and saved for LIC, Aditya Birla, ICICI, DSP, Axis. Report: `reports/source_coverage.html`.

**Next:** finish M1 gate report; operator picks 2 PFs for M3.
