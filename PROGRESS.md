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
| Kotak | ❌ | Radware bot manager on every path (corrected: no request ever got through) |
| HDFC | ❌ | 403 for everything incl. robots.txt |
| Max Life | — | cert expired; likely merged into Axis (to confirm) |

Latest E Tier I files fetched and saved for LIC, Aditya Birla, ICICI, DSP, Axis. Report: `reports/source_coverage.html`.

**Next:** finish M1 gate report; operator picks 2 PFs for M3.

## 2026-11-24: M3 holdings prototype (LIC + Aditya Birla, E Tier I)

**Changed**
- Adapters: LIC (paginated listing, month read from file), Aditya Birla (dated links). `nps run portfolios`; `nps run daily` polls PFs (days 1–20 daily, then weekly).
- Parser: shared PFRDA sheet reader (columns by header label, totals, sections, source row kept) + per-PF layout; unknown layouts quarantine.
- Schema 0005/0006: instrument, instrument_alias, portfolio_file, scheme_month, holding, corporate_action, mart_holding_change.
- C8 gates with per-row weight diagnosis; C1–C5 computed (flow, price effect, passive/active weight, minimum base, status, months held, rank, holders).
- API /api/holdings/schemes, /api/tracker, /api/popup, /api/moves. Web: /tracker (wide/compact, section totals reconciling to 100%, |flow| sort, hover popup with source rows, rules panel saved to saved_screen), /moves (same-month only).
- `nps verify --month YYYY-MM` → reports/verify_<month>.html (coverage, top 10 with source rows, 20 raw-vs-DB re-reads, biggest moves with C2/C3, quarantine/estimated, 30 popups to check).

**Verified**
- 82 tests pass (golden files for LIC Oct/Jul and Aditya Birla Oct/Aug; C2–C5 hand examples; loader idempotent; quarantine path).
- Loaded: LIC Mar–Oct 2026 (8), Aditya Birla Apr–Oct 2026 (7; Sep/Oct flagged). Every loaded month: Σ value = AUM exactly; 100% of value mapped.
- flow + price effect = Δ value to the paise on all 1,050 rows with both. verify_2026-08: 0/20 raw-vs-DB mismatches.
- Spot check: Kotak Mahindra Bank, LIC Oct 2026: ₹1,82,79,83,544.80 / 39,60,103 sh = ₹461.60 (popup shows ₹461.60, source row 19).

**Open**
- ~~Aditya Birla Sep/Oct quarantined~~ → loaded with flag after operator decision (TREPS 0% weight cell; see DECISIONS).
- M3 gate: operator checks 30 popups (reports/verify_2026-08.html §6).
- M1 gate: operator's 20-row spot check still pending.

## 2026-11-24: Widen, analytics, MSF, mutual-fund demo

**Changed**
- PFs: ICICI, DSP, Axis E Tier I added → 5 PFs (LIC Mar–Oct; Aditya Birla, DSP, ICICI Apr/Mar–Oct; Axis Apr–Oct; ICICI Jul missing at source). 36 PF-months, 0 quarantined, 5 flagged.
- MSF: official list (20) mapped 1:1 to codes; screener "MSF category" filter and "MSF schemes" group.
- Analytics page (/analytics): metrics (securities, top-10, HHI, cash, monthly turnover), AMFI large/mid/small mix, overlap heatmap + pair detail; NPS / small-cap MF switch. Biggest moves also switchable.
- Mutual funds: `nps run mf` (also in `nps run daily`); 5 small-cap funds, 25 fund-months; NAV history checked against AMFI.
- Reports: source_coverage.html gains a 36-AMC small-cap section; verify reports re-read raw cells with the header's unit.

**Verified**
- 111 tests pass. Every loaded file: Σ value = AUM (100.0000%).
- verify_2026-10 and verify_2026-08: 0/20 raw-vs-DB mismatches.
- NPS E Tier I Oct 2026: broad funds overlap 59–64%; DSP 32–38% (37 securities, top-10 57%).
- Small-cap MFs Oct 2026: small-cap share per AMFI 65.3% (Nippon) – 80.7% (Quantum) — all meet SEBI's 65% floor, an independent sanity check of parsing + cap mapping.

**Open for operator**
- Gates: M1 spot check; M3 30 popups (now verify_2026-10 has 10 schemes).
- Review: same-price duplicate lots (ICICI Bagmane REIT), mfapi.in as MF NAV source.
- Blocked PFs (SBI, UTI, Kotak, HDFC) and Tata: decide on outreach or a manual drop folder.

## 2026-11-24: Inbox for blocked funds
- `~/NPS Inbox` + folder watcher (`nps inbox install|status|remove`, `nps ingest`). Kotak layout added (and standard layouts for SBI/UTI/HDFC/Tata, unverified until a file arrives). Kotak Oct 2026 loaded via the watcher. 114 tests pass.
- Probes recorded: no sitemap/feed/archive route for SBI, UTI, Kotak, HDFC, Tata; Kotak note corrected (never got through).

## 2026-11-24: UI redesign (operator request)
- Design system: light/dark tokens, app shell (nav, data date, ₹ format, theme shared across pages), cards, dropdown multi-selects with counts, segmented controls, status badges, ⓘ tips and "How to read this page" panels driven by one glossary (web/lib/glossary.ts) that mirrors the code's definitions.
- Screener: filter dropdowns + removable pills, column picker, density, saved views (saved_screen), shareable URLs.
- Tracker: every header sorts (incl. each month by weight; Flow cycles largest trades → buys → sells), search, status/asset filters, summary cards, compact-view column picker, rules panel restyled.
- Biggest moves: fund picker, buys/sells, status, minimum size (server-side), totals, held-by.
- Overlap & metrics: fund picker (server-side; fewer funds unlock more months), sortable metrics, pair selectors.
- Fix found while testing: MF NAVs (to 23 Nov) had pushed the NPS returns date past NPS Trust's latest (20 Nov), dropping ranks; returns now use NPS NAVs only.

## 2026-11-24: Tracker categories, month summaries, mix popup, test suite
- Tracker: "By category" layout (default) with collapsible category rows and per-month subtotals (Equity, REIT/InvIT, Equity ETFs & funds, Gold & silver ETFs, Liquid & overnight funds, Cash/TREPS/NCA); "Flat list" keeps the old view. Month headers show AUM and fund NAV return; hover for AUM change, buys, sells and whether net money came in. Summary cards add fund return and AUM change. Weight-trend cells show the month range; hover lists each month's weight.
- Overlap & metrics: mix bar → hover/click card with every slice (bar, %, ₹).
- Tests: 129 Python (new: month stats vs hand-set NAVs, category rules, analytics mix sums to 100, moves filters) and 28 Playwright browser tests (all four pages, every new feature, light + dark, no console/API errors). Run: `uv run pytest` and `cd web && npm run e2e`.

## 2026-11-24: Company holders + My portfolio (look-through), carets
- **Company holders** (`/company`): search by name, ISIN or industry (or pick from the most widely held). Header with ISIN, industry, AMFI cap class; cards for funds holding, value held, like-for-like share change, money traded. "Shares held by all funds" per month, two ways: like-for-like (only funds loaded in every month shown) and all funds loaded that month (with n/m funds). Holders table: fund AUM, % of fund, value, shares per month with ▲/▼, flow, status; funds missing a month are marked ◦. NPS / small-cap MF universes kept apart; 3/4/6/12 months.
- **My portfolio** (`/portfolio`): enter ₹ per scheme (NPS and MF demo), saved in the `portfolio` table under the current user. Shows invested, companies owned, top-10 share, HHI, your mix (cap classes, REIT/InvIT, ETFs, cash), overlap between your schemes with a warning at ≥50%, and every company you own: ₹, % of you, a "via" popup splitting it by fund, % per month with ▲/▼ and the last month's change. Months are only those where every chosen scheme is loaded; skipped months are named ("no Jul 26").
- **Tracker**: ▲/▼ next to share counts in the wide view.
- **Fix found while testing:** a fund's first loaded month (or a month after a gap) was labelled NEW/HOLD although there was nothing to compare with (e.g. Kotak, Oct only). Now NA, "previous month not loaded". Marts recomputed.
- **Fix:** a Tailwind v4 grid syntax error (`[1fr,auto]`) wrapped the values under the bars in every BarList popup and stacked side-by-side cards; fixed in all 4 places. Crore figures now use Indian grouping (₹3,827.51 Cr).
- **Verified:** ₹6 L LIC / ₹3 L ICICI / ₹1 L Axis → ICICI Bank ₹67,219 (6.72%), equal to a hand calculation; mix sums to 100%. Tests: 147 Python (new: look-through vs value/AUM from raw holdings, like-for-like, same-month rule, overlap equals the overlap page, portfolio CRUD is user-scoped, input validation, NA status) and 44 Playwright (new: both pages; every caret checked against the number behind it on all three pages; save/reopen/delete leaves nothing behind; light + dark).

## 2026-11-24: Nifty sectors, sector view, default sort
- **Sector data:** NSE blocks automated access (recorded in `sources/nse_indices.yaml`). New job `nps/jobs/sectors.py` (runs in `nps run daily`, reads each raw file once) reads the MF disclosures already stored: 16 index lists across 7 month-ends (Nifty Bank 14, PSU Bank 12, Private Bank 10, IT 10, Pharma 20, Auto 15, Realty 10, Metal 15, Chemicals 20) and SEBI industries for 964 stocks. Migration 0009 (index_member, security_industry, reference_file_done). DB backed up first (`data/nps.db.bak-pre-0009`).
- **One sector per stock** (`nps/compute/sectors.py`): index member first, else SEBI industry → Nifty sector. Every equity holding is covered. Spot checks: HUL → Nifty FMCG (industry), Kotak/Axis → Nifty Bank (index), Infosys → Nifty IT (index), Reliance → Nifty Oil & Gas, L&T → Construction & Materials.
- **Tracker:** opens sorted by the latest month's weight (largest first; header says so). Layouts: Consolidated | By category | By sector. Sector groups show subtotals per month, "n in the index" / "index list not available" / "no Nifty sector index"; each holding says "in Nifty Bank" or "by industry: Diversified FMCG". New Sector filter.
- **Company page:** sector and its basis. **My portfolio:** "By sector" card and a sector column.
- **Tests:** 168 Python (new: title→index rules incl. FOF/ex-bank/Internet/EV traps, ISIN rules, priority & roll-up, real Nippon Oct file → Nifty Bank 14 incl. Kotak/Axis/HDFC Bank with weights ~100%, every industry in real files is mapped, job idempotent, sector subtotals = equity total, company/look-through carry sector) and 50 Playwright (new: default sort and its reset, sector placement of Kotak/Axis/HUL/Infosys, subtotals add up, sector filter, company sector, portfolio sector card).

## 2026-11-24: Mutual funds scaled out; fund picker
- **Universe:** 132 funds (7 categories x 25 AMCs) resolved from AMFI. **Loaded now: 49 funds, 9 AMCs** (Nippon, Helios, Baroda, Quantum, Groww, DSP, Union, SBI, UTI), up to 6 months each, 0 quarantined. New adapters: DSP (zip), Union (per-scheme, links in scripts), SBI (page's JSON list call), UTI (monthly API; schemes stacked as blocks in one sheet with the unit in the title).
- **Blocked by robots.txt -> inbox:** Axis, Kotak, Canara Robeco. **Site down:** ICICI Prudential (HTTP 504). **Recon pending:** Bandhan, Bank of India, Invesco, PGIM, quant, HSBC, LIC MF, Sundaram, Bajaj Finserv, Trust, AlphaGrep, PPFAS. Details: `sources/mf_amcs.yaml`.
- **Multi-asset funds** load with government / corporate debt, foreign stocks & funds, gold/silver, and derivative legs (long/short) as their own categories; the reconciliation follows each file's own treatment of derivatives (see DECISIONS). Found and fixed on the way: IN9 partly-paid shares were briefly read as government securities.
- **Sectors:** the sector job now reads zips and stacked blocks: Nifty FMCG and Healthcare constituents now come from DSP's ETFs (HUL shows "in Nifty FMCG"). Placeholder industries ("Not applicable") ignored.
- **Fund picker** (tracker, overlap, biggest moves, My portfolio): NPS / Mutual funds tabs, coloured category chips (Focused, LM, Flexi, Mid, Small, Innovation, Multi) with counts, fund-house dropdown, search, grouped list with months loaded. Biggest moves for many funds uses the best-covered month and names who is left out.
- **Tests:** 207 Python (new `tests/test_mf_scale.py` on real files: AMFI excerpt, UTI zip, DSP Jul/Apr zips, Groww, Union) and the Playwright suite incl. new `e2e/funds.spec.ts`.

- **Later the same day:** 5 more AMCs: quant (page method; futures rows with the underlying's ISIN become derivative legs), Sundaram (AjaxPro), LIC MF (consolidated Equity + Debt workbooks per month), PPFAS (TREPS by deal code), Invesco (monthly-holdings API). **Now 74 funds, 14 AMCs, 0 quarantined.** Fixes found on the way: a TREPS deal code that passes the ISIN check digit (quant 'INCBLO011026'); 'July2026' dates (Sundaram); 'Mkt Value' / '% of Net Asset' headers; months with several workbooks (equity / debt); a quantity disclosed in one month but not the other is NA, never guessed. ICICI moved to a token-gated API -> manual inbox. Still to do: Bandhan, Bank of India, PGIM, HSBC, Bajaj Finserv, Trust, AlphaGrep.
- **Remaining AMCs done:** Bank of India, PGIM, HSBC, AlphaGrep automated; Axis, Kotak, Canara Robeco, ICICI, Bandhan, Bajaj Finserv, Trust set up for the inbox (reason per AMC in `sources/mf_amcs.yaml`). Tests: `tests/test_mf_more_amcs.py` (quant futures legs, PPFAS TREPS code + foreign stocks, HSBC total, BOI repo lines, AlphaGrep gross total, Sundaram date, inbox recognises a mutual-fund file).
- **Local run (24 Nov, evening):** `nps run daily` clean (NAVs to 23 Nov, no errors; portfolios poll weekly after day 20). Header showed 204 "quarantined": all stale per-fund layout entries from earlier attempts whose files later loaded. Loader now clears a fund's layout entry when that fund loads from the same file; the 204 were cleared the same way. Open quarantines: 0.

## 2026-11-24: Overlap & metrics redesigned (operator: "too wide, no scheme-level selection")
- Three task views instead of one all-funds grid: **Compare funds** (basket of 2-10 funds from NPS and/or mutual funds, one-click presets per category, insight cards: average overlap, most alike pair, most distinctive fund, pairs above 50%; numbered heatmap with full scheme names; pairs ranked; pair drill-down with each fund's share in common names and links to company pages; metrics for the basket), **Find similar funds** (one fund vs every fund loaded that month, filter by same category / MF / NPS, one-click compare), **All fund metrics** (category chips, fund-house filter, search, sortable). URL holds the state of every view.
- API: `/api/overlap/similar`, pair shares (`a_common_w` ...), `universe=all`, `pairs=false` for the metrics view.
- Found while testing: DSP renamed its monthly zips in Aug 2026, so DSP had stopped at July without any error. Pattern widened (now through Oct) and a new check reports any fund house whose newest month trails the others by more than a month.
- Tests: 219 Python, 59 Playwright (new overlap flows; screenshots light + dark).
- **Missing fund houses made visible (24 Nov):** the fund picker lists the 7 fund houses we may not fetch (Axis, Kotak, Canara Robeco, ICICI, Bandhan, Bajaj Finserv, Trust) as "no data yet", with each fund, the plain reason and a link to the download page (`/api/mf/pending`). Fund houses sort case-insensitively ('quant' sat below 'Union'). 220 Python, 60 Playwright tests pass.

## 2026-11-30: Video content pipeline v1 (`nps content make` / `nps content render`)
- **What it does:** a video transcript (YouTube transcript panel text, SRT/VTT, or Whisper JSON) → caption fixes from `content/glossary.yaml` → where every fund, stock and topic is mentioned → a fact sheet of exact numbers from the local DB for the funds discussed → one AI request (Claude API if credentials exist, else `prompt_for_claude.md` to paste) → `render` builds youtube.md (titles, thumbnail text, description with chapters + "jump to" index + disclaimer), chapters.txt, shorts.md (English + Hinglish hooks), social.md, on_screen_cards.json, compliance.md, checks.md, START_HERE.md.
- **Checked by code, not by the AI:** chapters valid for YouTube (first at 0:00, ≥10 s apart, inside the video, ≥3), every % / crore / decimal number traces to the fact sheet or the transcript, description ≤ 5,000 characters (jump list trimmed first), X posts ≤ 280.
- **Fix found while testing:** a description still over 5,000 characters after the jump list was fully trimmed was written without a warning. checks.md now says "OVER THE LIMIT".
- **Verified:** October Multi Asset video end to end (19 chapters, 3,937 / 5,000 characters, 11 compliance flags). Tests: 240 Python (new `tests/test_content.py`, 20 tests: every transcript format incl. the real October captions, corrections longest-first and whole-word, short-name rules, mentions across caption lines, chapter fixes, untraced numbers, prompt contents, every rendered file, the length trim and the over-limit warning). No DB or network needed.
- **Not tested for real:** the direct Claude API call (no API key on this Mac).
- **Next:** Whisper transcription of OBS recordings (needs a model download: ask first); the live on-screen card overlay page for OBS (v2).

## 2026-11-30: Content studio page (the video pipeline in the app)
- **New page `/content`** ("Content studio" in the menu): paste or upload a transcript, or load the October example → pick category and month (only those with fund data are offered, with fund counts) → Make content → copy prompt / open claude.ai / paste reply / Build outputs (automatic when API credentials exist) → tabs: YouTube, Shorts & Reels (clip links jump to the second in the video), X, Instagram (slide previews), Threads, LinkedIn, On-screen cards, Compliance, Checks, Fact sheet, Mentions, Word fixes, Claude step (re-paste a reply). Copy button and limit counter on every text. **Word list** editor for `content/glossary.yaml`, checked before saving.
- **API `/api/content`:** options, sample, runs (list / create / detail), reply, glossary (get / put). Run ids are checked so a request cannot reach outside `reports/content/`. Pasted replies are accepted with text or a code block around the JSON; a cut-off reply says so.
- **Pipeline:** `make_text()` (from pasted text), `result.json` for the page, a re-run of the same video clears the old reply. **Fix found while testing other categories:** "Bank of Baroda" (a stock) also counted as a mention of the Baroda BNP Paribas fund; now the longest name wins.
- **Verified:** in the browser on the October example (bad paste → clear message; good reply → every tab), and a Small cap test transcript (both funds, 4 stocks, their numbers). Tests: 249 Python (new `tests/test_content_api.py`, longest-name test), 63 Playwright (new `e2e/content.spec.ts`, read-only so tests never change `reports/content`).
- **Next:** try on the next real videos and add word-list lines as names come up; Whisper for OBS recordings (asks first: model download); live OBS overlay for the on-screen cards.

## 2026-11-30: Codespaces + shared data (operator: "use it from GitHub, no local setup; offload from the Mac")
- **`nps data export | publish | pull`** (`nps/datashare.py`): a cleaned copy of the database (saved_screen, watchlist(_item), portfolio, alert_subscription emptied; the local user row kept), gzip with no timestamp so unchanged data gives an identical file, plus `manifest.json` (sha256, size, data as of, months). `publish` writes one parentless commit and force-pushes it to the `data` branch (no history, the repo doesn't grow). `pull` downloads from raw.githubusercontent.com, checks the checksum before replacing anything, keeps `nps.db.bak-before-pull`, and refuses to replace a database it didn't download (protects the Mac's original).
- **Published:** `data` branch commit 1848bd7, 12.5 MB, data as of 23 Nov 2026, 9 months of holdings. Verified by pulling it from GitHub into an empty folder (57 MB database, 41,584 holding-change rows, saved views empty) and serving the app from it: `/content` 200, 7 categories offered.
- **Codespaces:** `.devcontainer/devcontainer.json` (Python 3.12 image + Node 22, port 8000 opens by itself), `scripts/codespace-setup.sh` (install, build pages, pull data), `scripts/codespace-start.sh` (pull newest data, start the app detached). Not yet run in a real codespace (needs the operator's GitHub sign-in).
- **GitHub refresh trial:** `.github/workflows/refresh-data.yml`, manual only: pull → `nps doctor` → `nps run daily` → status, reports attached; publishes only when ticked and the run is ok/partial. No schedule until the trial shows which sources answer from GitHub.
- **Tests:** `tests/test_datashare.py` (8): personal tables emptied, identical re-export, parentless snapshot commit, URL from the git remote, pull installs / skips when current / keeps a backup / refuses a bad checksum / refuses to replace an original / says when nothing is published.
- **Next:** operator creates a codespace and runs the workflow once; then decide on a nightly schedule and which sources stay on the Mac.


## 2026-11-30: Live annotator + morning post drafts (operator: "highlight what I name on RupeeVest/NSE, cards with exact numbers, posts by 9am")
- **API `/api/annotate`** (`nps/api/annotate.py`, logic in `nps/content/annotate.py`): `entities` (every fund and holding in a month + category, spoken aliases, card data), `match` (which of them a sentence names), `sample` (October demo lines), `sessions` (save / list), `options`. Matching is the video pipeline's own code: `glossary.match_spans` now holds the longest-name rule for both. Card numbers come from `facts.move_row` on `mart_holding_change`, the same conversion as the fact sheet. CORS only for https://www.rupeevest.com, https://rupeevest.com, https://www.nseindia.com, only on `/api/annotate/`. Session saves must be JSON (415 otherwise), ≤ 2 MB (413), checked shape (400); file name `<yyyy-mm-dd-hhmm IST>-<slug>.json`, never overwritten.
- **Userscript** `annotator/nps-annotator.user.js` (Tampermonkey; RupeeVest + NSE pages; GM_xmlhttpRequest to 127.0.0.1 only): panel (title, month, category, speech source, Start / Stop & save, status), `SpeechSource` interface with two placeholders (type / paste; October demo replay at 1–100×), documented plug-in point for a local recogniser at 127.0.0.1:8765. Highlights names with a `<mark>` (background + box-shadow, no layout change), skips forms, inputs, buttons and editable areas, removes all marks on Stop. Cards bottom-right; download fallback if saving fails.
- **Branded cards** `nps/content/cards.py`: 1080×1350 PNG, title / one per fund or holding named / closing with the glossary disclaimer; channel name `config.CHANNEL_NAME`; Inter font bundled (OFL) so the Mac and the cloud draw the same. `nps annotate posts <session>` re-reads every card from today's database (an edited session can't put numbers on a card; differences are noted), picks the headline fund for a holding (the fund being discussed, else a named fund, else the biggest ₹ move), keeps every fund and the biggest moves when more than 18 names, and writes `facts.md`, `cards.json`, `prompt_for_claude.md`. `nps annotate check` lists numbers in `posts.md` that are not in `facts.md`, chapter problems and over-length posts. `nps annotate sessions | publish`.
- **Morning routine:** `content/routines/morning-posts.md`; Claude cloud routine "Morning post drafts" created, daily 08:42 IST (ready by 9; off the busy top of the hour): one branch `posts/<id>` and one GitHub issue "Posts: <title>" per new session. Never posts to social networks.
- **Demo committed:** `content/sessions/2026-11-30-1414-multi-asset-october-2026-demo-replay.json` (251 lines) made by the real userscript in headless Chromium replaying the October captions over a local test page (not RupeeVest), and its 20 cards in `content/posts/…/`. Found while testing: the "Demo finished" message was overwritten by the last line's result (fixed); a 251-line validation error was unreadable (now 3 lines); the first card cut kept only the first half of the video (now every fund + biggest moves); header text overlapped (fixed).
- **Tests:** 291 Python pass (new `tests/test_annotate.py`, 34: entities, card numbers = mart rows, longest name, corrections, agreement with the video pipeline, CORS, session save / list / bad shapes / oversize / non-JSON / ids that are paths, one card per name and image size, prompt numbers only from card data, edited sessions, number check, committed sessions valid). Browser check: `node tests/annotator/e2e_demo.js` (needs `nps serve`). Web app untouched.
- **Not tested for real:** Tampermonkey on the live RupeeVest / NSE sites (no access from here; the script only reads the page), and the routine's first run (after this is merged; see the PR).
- **Next:** operator installs the script and tries the demo on a RupeeVest page; first routine run opens an issue for the demo session; then a real recogniser (Whisper / Vosk: model download, ask first).

## 2026-11-30: Fix flaky "My portfolio" e2e failures (race in "Try an example")
- **Symptom:** `web/e2e/portfolio.spec.ts` failed intermittently on `main` and on `claude/confident-tesla-ojr3a1`: `lt-results` / `lt-row` never appeared. The failing test changed from run to run (here it was "a scheme cannot be picked twice", not the example-totals test).
- **Cause (from the Playwright trace, not the shared database):** the "Try an example" button keeps only the example schemes found in the scheme list (`/api/holdings/schemes`), which loads after the page appears. The test clicked at t=10 629.7 ms; that request only started at t=10 639 ms. The example was filtered against an empty list, so the form was set to zero rows and nothing was computed. The page snapshot showed the empty "Choose a scheme…" state. The example lives in the page, not in the `portfolio` table, so `nps data` emptying personal tables was not the cause.
- **Fix (page, not test):** `web/app/portfolio/page.tsx`: the button is disabled (tooltip "Loading schemes…") until the scheme list has loaded, and the form never drops to zero input rows. A real user clicking quickly hit the same bug.
- **Regression test:** new test in `portfolio.spec.ts` delays `/api/holdings/schemes` by 1.5 s, checks the button starts disabled, then that the example computes (₹10.00 L). It failed on the original page and passes with the fix. No test was skipped or loosened.
- **Verified** (shared DB from `nps data pull`, data as of 2026-11-23; cloud container with `/opt/pw-browsers/chromium` and `uv run nps serve` in a temporary, uncommitted Playwright config): full Playwright suite 64 passed, 0 failed; `uv run pytest -q` 291 passed; `portfolio` table empty after the run (tests left nothing behind).

## 2026-11-30: Post card styles (operator: "5-10 layouts… sketchy, pencil, painted, colours… lively, neony, sparkly, festive")
- **12 styles** (`nps/content/card_themes.py`): Midnight, Newsprint, Pencil sketch, Marker board, Watercolour, Pop colour, Glass gradient, Risograph, Neon night, Sparkle, Festive, Confetti. One shared layout in `cards.py` (same grid, margins and order of information), so a style changes only colours, typefaces and materials (pencil strokes and hatching, marker and highlighter, watercolour washes, halftone and misregistration, frosted glass, neon glow, glitter, garland and confetti). Fonts added under open licences: Kalam, Permanent Marker, Caveat Brush, Fraunces (`nps/content/fonts/README.md`); any glyph a display font lacks (₹, →) falls back to Inter.
- **Design rules, tested:** numbers always Inter with tabular digits (never handwriting); every text colour ≥ 4.5 : 1 contrast (WCAG AA) on its surface, badges and accents included; status always in words; decoration only in text-free strips (never under text); textures seeded from the slide, so re-renders are identical.
- **Website:** Content studio → **Post styles** (`/content/styles`): gallery with 3 previews per style, swatches, "best for"; full-size viewer (← → keys, filmstrip, "same card in other styles"); download one card or a zip, JPG or PNG; "Use for drafts" saves `content/post_style.yaml`. Works at phone width. API: `/api/annotate/styles`, `styles/default`, `sessions/{id}/slides|render|export`. Renders are cached in memory and in `reports/card-cache`, at most two at a time per lane (thumbnails / full size).
- **CLI:** `nps annotate posts --style --format png|jpg`, `nps annotate styles [--use <style>]`, `nps annotate examples` (writes `docs/post-styles/`, 12 example strips + README gallery). The morning routine uses the saved style.
- **Found while testing:** Pillow replaces (does not blend) see-through colours drawn on an image with its own transparency, so Pop's "tint" circle and Glass panels came out solid white (all drawing now on RGB images); Marker, Watercolour and Riso accent text was below 4.5 : 1 (fixed; accent text added to the contrast test); Festive's garland covered the header and Sparkle's stars sat on text (decoration zones added); the gallery's 36 thumbnails starved the server on a cold start (render lanes + disk cache, page loads the card list first); a click could be lost during a router navigation (view state moved out of the router); the phone layout overflowed (fixed).
- **Tests:** Python: 291 + 27 new in `tests/test_card_styles.py` and 4 more in `tests/test_annotate.py`; Playwright: `web/e2e/styles.spec.ts` (3) with the content studio tests, 3 runs in a row green. Web build clean.

## 2026-11-30: Card editor, brand kit and sizes (operator: "customisations to all fields… to edit and generate")
- **Card editor** (Post styles → ✎ Edit cards, or Edit this card in the preview): words on the first and closing cards; which cards and their order (move, remove, add the ones left out, up to 18); a display name per card; for a holding, the headline fund and the other funds listed (≤ 3). Live preview of unsaved edits (`POST …/preview`), Save / Undo / Back to automatic. Stored per session in `content/edits/<id>.json` (`nps/content/edits.py`) and applied by the website, `nps annotate posts` and the morning routine.
- **Locked, by design:** every number (% of fund, ₹ bought/sold, change in units, assets), the status, which fund holds what, the source line and the disclaimer. The edits format has no field for any of them (unknown fields are refused), a number typed into a title must already be a card number, and a display name must share a word with the disclosed name or its spoken aliases.
- **Brand kit** (`nps/content/brand.py`, panel on the page): channel name, @handle (footer on every card, "Follow @…" on the closing card), accent colour, logo (checked to be a real image, resized to ≤ 512 px). The accent keeps its hue and is lightened or darkened per style only as much as 4.5 : 1 contrast needs (`card_themes.readable`).
- **Sizes:** Feed 4:5 (1080 × 1350), Square 1:1 (1080 × 1080, compact layout: fewer lines and rows, never cut text), Story 9:16 (1080 × 1920: the same card with free space above and below for Instagram's buttons, where decoration may go). One geometry object (`card_themes.Geo`) replaces every fixed canvas size in the 12 styles. Size picker on the page; `--size` in the CLI; default size saved with the default style.
- **Found while testing:** a variable named like the new geometry shadowed it in two styles (crash, caught by tests); a typical brand red was refused by 10 of 12 styles under the earlier "only if readable" rule (now adapted per style instead); the Neon floor crossed the footer in stories (moved below); pressing Esc in the editor also closed the preview behind it (fixed). Portrait cards are byte-identical to before.
- **Tests:** 50 new in `tests/test_card_edits.py` (edits apply everywhere and numbers stay the mart rows; refused edits: invented numbers, renaming to another company, numbers in names, bad funds, duplicate/unknown/empty card lists, number fields, over 18 cards; live preview never saves; brand checks and logo; accent contrast across all styles and tones; every style in square and story; sizes in render and export; default size). `tests/conftest.py` keeps edits, brand kit and style files out of the repo during tests. Playwright: 2 more (editor, sizes + brand kit), read-only.

## 2026-12-10: Fund scorecard and on-screen scores for recording (operator request)
- **Scores** (`nps/compute/scorecard.py`, settings in `content/scorecard.yaml`): per fund, per month, within its category: Returns, Right calls, Chart timing, Asset calls, Sector picks, Defence, Sideways, and a weighted overall score and rank. Anything without enough data is "not scored" with the reason.
- **On screen** (`nps/overlay/`, `/overlay`): transparent page for an OBS Browser source: score card, one score, right / wrong call stamp, ranking, who caught it. Driven from the new **Fund scorecard** page (`/scorecard`) or from RupeeVest with `userscripts/mmr-score-remote.user.js` (Option+S / N / B / C / H).
- **Fix:** mutual-fund NAVs were lost for every day the daily job did not run (AMFI's file has only the latest day; nothing ran 24 Nov - 9 Dec). The history is now fetched again when the newest NAV is more than 4 days old. 1,451 NAVs recovered.
- **Data:** `nps run daily` on 10 Dec: 76 November fund portfolios, NAVs to 9 Dec. Partial: HSBC's November file quarantined (5 funds), Baroda BNP page had no links, NPS Trust returned empty NAV files.
- **Checked:** on real data, October trades judged by November prices agree with the operator's own comments in the October video (quant's silver and Reliance, DSP's cash). Tests: `tests/test_scorecard.py`.
- **Not checked yet:** how the overlay and the page look in a browser and in OBS (the preview needs approval on the Mac).

## 2026-12-13: GitHub refresh trial #1 (operator: "free check first")
- **Run:** Actions → Refresh data #1 (run 49125699892), manual, publish unticked: success in 25 min, daily = partial, nothing published. Same day `nps doctor` on the Mac for comparison.
- **Same on both:** NPS Trust (NAV, PDFs, PF links), Aditya Birla, Axis, DSP pension funds, AMFI answer; SBI, UTI, Kotak (bot checks), HDFC (403), Tata (502), Max Life (expired certificate) and NSE (timeouts) fail. Daily NAVs to 11 Dec, returns and holding changes computed in the cloud.
- **Lost in the cloud only:** LIC Pension Fund (certificate chain: the site omits its intermediate certificate; the Mac's trust store fills it in, Linux does not), ICICI Pension Fund (403 from GitHub), and fund houses HSBC (timeout), Sundaram (timeout) and Union (connection refused), which all worked from the Mac on 10 Dec. Likely they refuse foreign or data-centre addresses; untested from an Indian server.
- **Next:** decide hosting (operator); if an India server, run `nps doctor` there before moving the nightly job.

## 2026-12-14: Ready to host: Google sign-in, users database, roles, admin, caching, any asset class in the X-ray (branch `hosting`)
- **Users database** `data/users.db` (accounts, sessions, saved portfolios/screens/watchlists/alerts, admin history), own migrations; saved work moved from nps.db on first start (here: the "Tracker rules" screen).
- **Google sign-in** (hosted mode, `NPS_AUTH=google`); local mode unchanged. Visitors browse and use the X-ray; saving needs an account; "Your data" page (download everything, delete account); privacy page.
- **Admin page** `/admin`: status (runs, cache), held-back files (close with a reason), upload monthly files (same checks as the inbox), people and roles, change history with undo. Video tools hidden from non-admins on the hosted site.
- **X-ray:** any mix of NPS schemes, mutual funds, shares held directly; crypto/gold/deposits saved but listed as not included; one unknown or out-of-month fund no longer blocks the result.
- **Speed (real data, TestClient):** repeat calls ~1 ms (were 5–120 ms); screener 708 KB → 70 KB gzip; company search 48 → 1 ms; X-ray 15 → 9 ms.
- **Deploy kit:** `deploy/` (Compose with Caddy, env template, cron), `nps backup --to`, `docs/hosting.md` (exact checklist).
- **Tests:** pytest 463 passed (35 new: sign-in flow incl. bad answers, sessions, roles, cross-site refusal, operator tools hidden, delete/export, audit + undo, cache HIT/304/gzip/invalidation, never caching personal answers, legacy move, X-ray month choice, shares held directly, crypto left out). Browser: local and hosted (simulated Google answer / admin session) checked by hand.
- **Not tested:** real Google, Oracle, DuckDNS, Caddy; the image on Arm.

## 2026-12-14 (evening) — Hosted site: GitHub Pages + Firebase, no server
- Oracle: account, API key and network made; the free Arm server was out of capacity in Hyderabad for 11 tries (1 and 2 cores). Retry stopped. Operator chose a no-server setup instead.
- `nps site build`: ~10,400 files, ~210 MB, ~7 min (company pages are the slow part). `scripts/check_site.py`: **2,081 requests, 0 differences** from the API (tracker 979, popups 300, X-ray 152, two-fund comparison 151, company 150, moves 123, analytics 96, similar 75, search 48, others).
- Browser preview of the GitHub Pages build (`scripts/serve_site.py`, launch config "site"): screener, tracker, moves, company, analytics and X-ray all load from files with no server.
- Firebase layer written (sign-in, saved portfolios/screens, admin people/roles/history/undo, account download/delete) with Firestore rules; **not tested yet** (needs the operator's Firebase project).
- `.github/workflows/site.yml`: nightly 23:30 IST + on main + by hand; size check; check_site gate; deploy to Pages. **Not run yet.**
- `nps run daily --publish` publishes the database for the website after the update.
- pytest 463 passed; web type-check clean.
- Next: operator creates the Firebase project (docs/hosting.md step 1) and turns on Pages; then merge to main, publish data, first deploy, test sign-in for real.
- 2026-12-14 (late): **set up and pushed.** Firebase project `nps-tracker-517716` (Spark): Google sign-in on, authorised domain `ai-for-decision.github.io`, Firestore in asia-south1 (Mumbai) with `deploy/firebase/firestore.rules` published, `config/admins` holding the operator's Google account. Repository variable `FIREBASE_WEB_CONFIG` set; GitHub Pages source = GitHub Actions. `nps data publish` (data as of 2026-12-09); `hosting` pushed to `main` (c478d78), first "Publish website" run started.
- 2026-12-15: **live** at https://ai-for-decision.github.io/NPS-Tracker/ (first "Publish website" run passed every step incl. the API check). Everything moved to GitHub: "Refresh data" nightly at 22:00 IST (publish, downloaded files to Releases `raw-YYYY-MM`, `inbox/` uploads, then site rebuild), online Admin → Data updates tab, LIC certificate fix (verified Linux-style: fails without, verifies with). First hand-started refresh run in progress.
