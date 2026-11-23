# CLAUDE.md: NPS Portfolio Tracker (agent build guide)

_Last updated 23 Nov 2026. Put this file in the repo root as `CLAUDE.md`; Claude Code reads it at the start of every session._
_Full requirements and correctness rules: "NPS Portfolio Tracker: Requirements & Architecture v0.1" (Claude Docs). When this file and that doc disagree on v0 choices, this file wins._

---

## 1. Mission

Build a Rupeevest-style, more advanced tracker for **NPS schemes**: daily NAV/returns, monthly holdings, month-on-month changes, hover popups, rule highlights, allocation and overlap analytics.

- **Who builds:** AI agents (you) develop and test all code.
- **Who verifies:** one human operator (the user). The operator does not write code. They review verification reports, check numbers against source files, and approve gates.
- **v0 target:** runs on the operator's laptop, fully offline after each data refresh, with no manual downloads ever.
- **Later:** the same system hosted for other users (logins, watchlists). Design for it now; don't build auth yet.

## 2. Operating rules for the agent (read before every task)

1. **Vertical slices first.** Get one pension fund, one scheme (E Tier I), and 3 months working end to end (fetch → DB → UI) before widening to more. Never build all scrapers before any UI.
2. **Never invent data.** If a source fails, is ambiguous or doesn't match, record it, quarantine it, and report it. Never fill gaps with guesses, never hardcode numbers, and never "fix" a total to make it reconcile.
3. **Fetch live, keep everything.** Scrapers fetch from the real websites; the operator never downloads anything. Save every fetched file under `data/raw/` keyed by SHA-256. Tests are built from these real files.
4. **Done means verified.** A task is done only when its checks pass AND its verification report exists in `reports/`. Say what you ran and what it printed. Don't say "should work".
5. **Stop at gates, not before.** Work autonomously through a milestone. Stop and ask the operator only at a gate (section 8), or for a decision that's hard to reverse (schema change after data is approved, deleting data, a new paid service).
6. **Small commits.** `git commit` after each green step, with a clear message. Append to `PROGRESS.md` (what changed, what was verified, what's next) and `DECISIONS.md` (choice, why, alternatives).
7. **Be a polite scraper.** At most 1 request every 2 seconds per host, a descriptive User-Agent, retries with backoff, conditional GET where supported, and respect robots.txt where present. Never bypass logins, captchas or paywalls. If a site blocks you, report it.
8. **Deterministic parsing.** Parsers are code you write and test. Don't use an LLM to read files at runtime in v0.
9. **Correctness rules C1–C8 in the requirements doc are mandatory.** Every number shown in the UI has one definition in the code, and a test covers it.

## 3. How data reaches the laptop (why scrapers run locally)

- The scrapers run **on the operator's laptop**, which has normal internet access. A cloud chat sandbox can't reach the NPS sites, but Claude Code on the laptop can, so you build and test the scrapers against the live sites from here.
- **First discovery (Milestone M2):** visit each pension fund's disclosure page yourself, work out where the portfolio files are linked and how (static HTML, JS-rendered, a dropdown, a POST form), and write that into `sources/<pf>.yaml`. Use plain HTTP first; use Playwright only if the page needs JavaScript.
- **Discovery is code, not a hardcoded URL.** Each adapter finds the newest file links on the disclosure page by pattern (scheme name and month), so new months are picked up automatically.

Starting URLs (verify; they may have moved):

| Source | URL |
| --- | --- |
| NAV, all schemes (daily) | https://npstrust.org.in/nav-report-excel |
| NAV, scheme-wise history | https://npstrust.org.in/scheme-wise-nav-report-excel |
| NPS Trust monthly scheme PDFs (cross-check) | https://npstrust.org.in/archive/scheme-return |
| PF list with portfolio links | https://npstrust.org.in/disclosures#SchemePortfolio |
| SBI | https://www.sbipensionfunds.co.in/disclosures/portfolio-details/ |
| LIC | https://www.licpensionfund.in/index.php?option=com_content&view=article&id=72 |
| UTI | https://www.utipension.com/retirement-solutions?ID=3 |
| HDFC | https://www.hdfcpension.com/public-disclosures/ |
| ICICI | https://www.icicipension.in/ |
| Kotak | https://www.kotakpensionfund.com/Kotak/Portfolio |
| Aditya Birla | https://pensionfund.adityabirlacapital.com/Public_Disclosure.aspx |
| Tata | https://tatapensionfund.com/public-disclosure-and-nav |
| Axis | https://axispensionfund.com/public-disclosures/portfolio-details |
| DSP | https://www.dsppension.com/public-disclosures |
| Max Life | Not linked on NPS Trust; find it |
| Equity prices | NSE end-of-day bhavcopy |
| Index constituents | NSE index pages (Nifty 50, Next 50, Midcap 150, Smallcap 250, Nifty 200) |
| Market-cap classes | AMFI half-yearly list |

## 4. v0 stack (chosen for minimal setup and offline use)

| Piece | v0 choice | Later (hosted, multi-user) |
| --- | --- | --- |
| Python env | `uv` (user-space install, no admin rights) | same |
| Database | **SQLite**, one file `data/nps.db` (WAL mode) | PostgreSQL 16; same schema through SQLAlchemy Core + Alembic |
| Raw files | `data/raw/<source>/<yyyy-mm>/<sha256>.<ext>` | Cloudflare R2 / S3 |
| Scraping | httpx + selectolax; Playwright only where needed | same |
| Parsing | python-calamine / openpyxl (XLSX), pdfplumber (PDF) | same |
| Compute | Python (polars) writing `mart_*` tables after each load | Postgres materialised views optional |
| API | FastAPI on `localhost:8000` | same, behind Caddy + CDN |
| Web | Next.js + TypeScript on `localhost:3000`, TanStack Table, Apache ECharts, shadcn/ui + Tailwind, Floating UI | same |
| Scheduler | OS scheduler (launchd on macOS, Task Scheduler on Windows) calling `nps run daily` | systemd timer or cron on an India-region server |
| Tests | pytest (golden files), Playwright e2e for key pages | + CI |

Portability rules, so moving to Postgres is a config change:

- No SQLite-only SQL.
- Use ISO dates and integer paise or Decimal for money; never floats for stored values.
- All schema changes go through Alembic.
- Use the `DATABASE_URL` env var.

## 5. Multi-user readiness (design now, build later)

- Create these tables now: `app_user`, `watchlist`, `watchlist_item`, `saved_screen` (rule JSON), `portfolio` (look-through input), `alert_subscription`.
- Every user-owned row has `user_id`. In v0 there is one seeded user (`id=1, name='local'`) and no login.
- Rules from the highlighter panel and look-through inputs are stored in these tables, not in browser localStorage, so they carry over when logins arrive.
- The API reads the user id through one dependency `current_user()`. In v0 it returns user 1; later it reads the session. No other code changes should be needed.
- Market data (holdings, NAV, reference data) is shared and never user-scoped.

## 6. CLI the agent must build (the operator only ever runs these)

```
nps doctor                 # checks tools, DB, internet reachability per source
nps run daily              # NAV + prices + portfolio polling + compute; safe to run repeatedly
nps run backfill --from 2023-01
nps verify --month 2026-10 # builds reports/verify_2026-10.html for the operator
nps serve                  # starts API + web, opens the browser
nps schedule install       # installs the OS scheduled job; `nps schedule status|remove`
nps status                 # last runs, what's missing this month, quarantine count
```

## 7. Scheduling and offline behaviour

- **Plain code runs on a schedule; the agent doesn't.** `nps run daily` is deterministic Python. It costs nothing and needs no AI. An agent is involved only when something breaks.
- **When it runs:** 22:00 IST daily, plus "run at login/wake if the last success was over 20 hours ago".
- **Catch-up:** a laptop that is asleep misses runs. Every job works from "since last successful run", not "today", so one run fills every missed day and month. Jobs are idempotent (hash dedupe), so running twice is harmless.
- **What a run does:**
  - NAV every day;
  - prices on trading days;
  - polls portfolio pages daily on days 1–20 of the month, then weekly;
  - checks index, AMFI and corporate-action lists weekly;
  - recomputes the affected marts.
- **Offline:** the UI and API read only the local DB and files. With no internet, everything works on the last downloaded data; a banner shows "data as of <date>". Only `nps run` needs internet.
- **Notifications (v0):** a macOS/Windows desktop notification, plus a line in `reports/runs.log`, on a failure, a quarantined file, or a missing PF after day 15. Telegram is optional later.
- **Agent-assisted upkeep (after M4):** when a run quarantines a file because a layout changed, the operator opens Claude Code and says "fix the quarantine". The agent writes or updates the adapter, adds a golden test from the new file, runs `nps verify`, and stops for approval. A Claude desktop scheduled task can automate this, but never auto-publishes.

## 8. Milestones and gates (prototype = end of M3)

Times are estimates for agent work plus operator review (Guessing).

**M0: Setup (day 1).** Scaffold the repo (layout below), install uv, Python 3.12 and Node 22 in user space, `git init`, `nps doctor`.
- *Gate:* `nps doctor` is all green, or lists exactly which sources are unreachable.

**M1: NAV slice (days 1–3).**
- NAV scraper and full history backfill.
- Scheme and variant master, built from the NAV file. A portfolio belongs to a scheme; a NAV belongs to a variant (Tier I GS / Direct, Tier II, etc.).
- Returns 1D–10Y and since inception; category ranks.
- Screener page F1 with filters, sort, URL state and dark/light theme.
- *Gate:* the operator spot-checks 20 schemes' 1Y/3Y/5Y returns against NPS Trust. All match to 2 decimal places.

**M2: Source recon (days 2–4, alongside M1).**
- Visit all 11 PF disclosure pages and write `sources/<pf>.yaml`: how links are found, file format, whether ISIN and quantity are present, how far back history goes, whether JS is needed, publish day.
- Fetch the latest month of E Tier I from every PF.
- Report `reports/source_coverage.html`: one row per PF and scheme family, a ✅/⚠️/❌ per field, and a link to the saved raw file.
- *Gate:* the operator reviews the matrix and picks the 2 easiest PFs for M3.

**M3: First holdings slice: PROTOTYPE (weeks 2–3).**
- Instrument master and alias table.
- Parsers for the 2 chosen PFs, E Tier I, last 6 months.
- Correctness rules C1–C8.
- Prices for C1–C3.
- Tracker page F2 (wide and compact views), big-change sort F3, hover popup F4, rules panel F5 (saved to `saved_screen`).
- `nps verify` report.
- *Gate:* the operator checks 30 popups against the source files using the report's source links. Zero mismatches; any mismatch becomes a fixture and a fix.

**M4: Widen (weeks 4–6).** All PFs for E Tier I, then C, G, Tier II, government schemes and MSF. Turn on the scheduler. Cross-PF "biggest moves" view.
- *Gate:* 2 consecutive monthly cycles load unattended with no manual fixes.

**M5: Analytics (weeks 6–8).** Index buckets A1 (point-in-time membership), allocation visuals F6, look-through A2, overlap and compare A3, decision metrics A4.
- *Gate:* buckets sum to 100%; overlap matches a spreadsheet check on 3 pairs.

**M6: Share with others (later).** Postgres, hosting on an India-region VM, auth, per-user watchlists and alerts.

## 9. What the operator receives to verify (every gate)

`reports/verify_<month>.html` contains:

1. A coverage table: PF × scheme → loaded / missing / quarantined, row count, Σ weight, Σ value vs AUM.
2. For each scheme, the top 10 holdings next to a link that opens the raw source file at the right sheet and row (or PDF page).
3. 20 random rows with the source value and DB value side by side.
4. The biggest moves this month (flow ₹), each with its C2/C3 breakdown.
5. Anything quarantined, unmapped or estimated, with the reason.

The operator replies "approved" or lists problems. Approved months are frozen as golden fixtures in `tests/golden/`.

## 10. Repo layout

```
nps-tracker/
  CLAUDE.md  PROGRESS.md  DECISIONS.md  README.md
  pyproject.toml                # uv-managed; console script `nps`
  nps/
    cli.py
    config.py                   # DATABASE_URL, paths, politeness settings
    sources/                    # one module per source: discover() + fetch()
    parsers/                    # one module per PF + layout fingerprint
    normalise/                  # instrument mapping, corporate actions, C8 gates
    compute/                    # marts: holding_change, buckets, overlap, metrics
    api/                        # FastAPI app, routers, current_user()
    reports/                    # verify + coverage report builders
  db/migrations/                # Alembic
  sources/*.yaml                # per-PF discovery notes written in M2
  web/                          # Next.js app
  data/                         # gitignored: nps.db, raw/, quarantine/
  reports/                      # gitignored HTML reports + runs.log
  tests/golden/<pf>/<yyyy-mm>/  # approved raw file + expected.csv
```

## 11. Definitions to implement exactly (summary; full text in the requirements doc)

- **Value:** quantity × month-end price (disclosed market value preferred). AUM × weight is an "estimated" fallback only.
- **Flow ₹** = (qₜ − qₜ₋₁) × Pₜ; **price effect** = qₜ₋₁ × (Pₜ − Pₜ₋₁). Adjust qₜ₋₁ for corporate actions first.
- **Passive weight** = wₜ₋₁ × (1 + rᵢ) / (1 + rₚ); **active Δw** = wₜ − passive weight.
- **Minimum base:** previous weight < 0.05% or previous shares < 1% of current → "NEW (from negligible)"; never print a 6-digit %.
- **Status:** NEW, EXIT, ADD/TRIM (|Δq| ≥ 5%), HOLD, REENTRY.
- **Derivative legs** are separate positions. Show gross and net exposure.
- **Same-month rule:** never mix months across PFs; show the as-of date everywhere.
- **Load gate:** Σ weight within 100% ± 0.5%, Σ value within 1% of AUM, at least 98% of value mapped, otherwise quarantine.

## 12. UI quality bar

- Clean and fast: the screener filters 300 rows in under 100 ms; a tracker page loads in under 1 s from the local DB.
- Tabular numerals; Indian number format toggle (lakh/crore vs K/M/B); light and dark themes; sticky header and first column; dense and comfortable row modes.
- Keyboard: `/` search, `j`/`k` move between rows, `c` add to compare.
- Popups open on hover after 150 ms, pin on click, are keyboard-accessible, and use server-computed numbers only.
- Charts: treemap or sunburst for composition, stacked bars to compare, stacked area for drift. No 3D charts; no pie charts with more than 5 slices.
