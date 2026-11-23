<!-- Snapshot of the Claude Doc 'NPS Portfolio Tracker - Requirements & Architecture v0.1' (rev 14). The doc is the source of truth. -->

# NPS Portfolio Tracker — Requirements & Architecture v0.1

 · 

## Summary

Build a server-side pipeline (scrapers → raw store → parsers → Postgres) with a read-only API and a Next.js front end. Every month-on-month number is computed once in the database, never in the browser. The tracker, popups and rules are Phases 0–2, about 10–12 weeks for 1–2 engineers (Guessing). Analytics and overlap follow in Phases 3–4.

<bold>Uncomfortable truths that shape the design</bold>

<bold>The Tampermonkey approach computes from rendered table cells, and the screenshot shows the cost.</bold> ITC shows "+613187.3%" shares (675 → 41,39,689) and a holding change of "+₹109.64 Cr" against a "-0.00%" base. A tiny or net-negative base makes % change meaningless, and AUM × weight ≠ value when the weight is net of a hedge. The fix: compute value as quantity × price, store derivative legs separately, and apply a minimum-base rule (Section: Correctness rules).

<bold>NPS equity schemes are large-cap heavy, so overlap between them will be high (Guessing 60–90% by weight).</bold> A "% common stocks" number will say little. The insight is in weight differences, active bets against the index, and how each fund trades.

<bold>No 3D charts.</bold> 3D pies distort area and hide small slices. Use a treemap or sunburst for composition, stacked bars to compare funds, and stacked area for drift over time.

<bold>A returns screener alone is not a moat.</bold> npsnav.in already offers free NAV history and an API across 282 NPS variants for non-commercial use. Holdings analytics is where this product wins.

## Build approach (decided 23 Nov 2026)

<bold>AI agents write and test all the code; the operator verifies at each gate and writes no code.</bold> The agent's working guide is the project file <code>claude/nps-tracker-build-plan.md</code>, copied into the repo as <code>CLAUDE.md</code>. Where it differs from this doc on v0 choices, that file wins.

<bold>Runs locally first:</bold> Claude Code (desktop app, Code tab) works on the operator's laptop, where the scrapers can reach the live sites. There are no manual downloads: adapters discover and fetch files themselves.

<bold>v0 simplifications:</bold> SQLite in one file instead of Postgres, the OS scheduler instead of Docker, and Python-computed mart tables. The schema stays portable through Alembic, so the later move to Postgres is a config change.

<bold>Offline:</bold> the UI reads only local data; only <code>nps run daily</code> needs internet. Missed runs on a sleeping laptop catch up automatically.

<bold>Multi-user ready:</bold> user, watchlist and saved-screen tables exist from day one, with a single local user. Logins come with hosting.

<bold>Prototype = M3, about 2–3 weeks (Guessing):</bold> NAV screener plus a full holdings tracker (popups and rules) for 2 pension funds' E Tier I schemes, verified against source files.

## Goals, users and scope

<bold>Goal:</bold> the most accurate month-on-month view of what every NPS scheme holds and how it trades, fast enough to scan 100+ schemes in seconds.

<bold>Non-goals for v1:</bold> mutual funds (the data model supports them later), user accounts with stored portfolios, advice or recommendations, intraday data.

<bold>Users and the questions they ask</bold>

| User | Question |

| NPS subscriber or advisor | Which pension fund do I pick or switch to, and what am I actually buying? |

| Market watcher | What did pension funds buy or sell this month, and in which stocks do they agree? |

| You (power user) | Which positions moved hard, judged by my own rules, across every scheme at once? |

<bold>Scheme universe.</bold> A portfolio belongs to a scheme; a NAV belongs to a variant. npsnav lists Tier I GS, Tier I Direct and Tier II Direct as separate NAVs for the same Kotak E scheme. Model them as variants that share one portfolio, so holdings are never duplicated.

| Family | Schemes | Tiers / variants |

| Active Choice asset classes | E (equity), C (corporate bonds), G (G-secs), A (alternatives) | Tier I, Tier II; GS / Direct |

| Government sector | Central Govt, State Govt, Corporate CG, UPS CG | Tier I |

| Composite / other | Tier II Composite, Tax Saver Tier II, NPS Lite, APY, Vatsalya | As listed by NPS Trust |

| Multiple Scheme Framework (MSF) | PF-designed schemes in PFRDA risk categories (Category A = 80–100% equity) | Moderate / high-risk variants |

There are 11 pension funds: Aditya Birla, Axis, DSP, HDFC, ICICI, Kotak, LIC, Max Life, SBI, Tata, UTI. The scheme list must be data-driven, rebuilt from the NAV file each week, because MSF schemes appear and get renamed (PFRDA required renames in Aug 2026).

## Functional requirements

<bold>F1. Screener (home page): better than npsnav.</bold> Faceted filters (pension fund, scheme family, asset class, tier, variant, MSF category) as chips with counts, plus search with the "/" shortcut. A virtualised table with sortable columns: NAV, 1D/1W/1M/3M/6M/YTD/1Y/3Y/5Y/7Y/10Y, category rank and rank change, AUM, and this month's holdings-change score. Every filter and sort lives in the URL so views can be shared. Sparkline per row. A compare tray takes 2–4 schemes to the overlap page.

<bold>F2. Portfolio tracker per scheme.</bold> Two view modes:

<bold>Wide:</bold> N months side by side (4 by default, up to 24), with % of AUM and shares per month, as on Rupeevest.

<bold>Compact:</bold> one row per holding with sparkline of weight, current shares, ₹ value, Δ shares, Δ value, flow ₹, active weight change, months held.

Separate tabs or sections for equity, debt (G-sec, SDL, corporate, CP/CD, T-bill), REIT/InvIT, ETF/MF units, cash/TREPS/net current assets. Totals row per section reconciles to 100% ± 0.5%, and a mismatch is shown, not hidden.

<bold>F3. Sorting by big changes.</bold> Default sort = |flow ₹| (money actually traded), not % share change. Other sort keys: active weight change (pp), Δ shares %, NEW, EXIT, months held. The "Biggest moves" view lists the same across all schemes, filterable by PF, family and sector.

<bold>F4. Hover popups (replaces the Tampermonkey popup).</bold> Server-computed, never parsed from the DOM. Shows: month-end price, holding ₹ (quantity × price), shares Δ (absolute and %, or "NEW"/"EXIT"/"from a negligible base"), weight Δ split into <bold>trade</bold> vs <bold>price drift</bold>, flow ₹, rank in the scheme, holders count across NPS ("7 of 11 PFs hold it"), and a 12-month mini chart of shares. Opens on hover with a 150 ms delay and pins on click; keyboard-accessible.

<bold>F5. Rules and highlights (replaces the highlighter).</bold> Same rule builder as the current panel (base month, target month, metric, condition, threshold, name filter, colour), plus:

metrics: flow ₹, active weight change, and price-adjusted % change;

a minimum-base filter (for example, ignore positions under 0.10% of AUM);

filters by sector, market-cap bucket and asset type;

scope: one scheme, a set of schemes, or every scheme.

Rules are saved in the browser in v1 and as server-side "screens" with optional email/Telegram alerts in v2. A matching row shows a coloured edge marker and a legend of which rules fired.

<bold>F6. Allocation visuals.</bold> Per scheme and for a combined portfolio:

treemap: asset class → sub-class → issuer;

stacked bar comparing schemes by asset class or sector;

stacked area of allocation over 12–36 months to show drift;

for debt, a duration × rating grid.

No 3D and no pie charts with more than 5 slices.

## Analytics requirements

<bold>A1. Index-bucket exposure.</bold> For each scheme and month, the equity weight split into five buckets: Nifty 50, Nifty Next 50, Nifty Midcap 150, Nifty Smallcap 250, and other (unlisted, or outside the Nifty 500). Index membership must be <bold>point-in-time</bold>: a stock counts as Nifty 50 only for the months it was in the index. Show it as a stacked bar per scheme next to the benchmark's own split (Nifty 200 for E schemes), and as stacked area over time. Users can query it ("schemes with >15% outside Nifty 100") and sort the screener by any bucket.

<bold>A2. My retirement look-through.</bold> Input: a list of schemes with ₹ amounts or % shares of one total. Output:

₹ and % exposure per stock, issuer, sector, index bucket and asset class, all combined;

the top 20 combined positions, and which schemes contribute to each;

concentration (top-10 weight, effective number of stocks = 1 / Σw²);

for E/C/G splits or Auto Choice, the user enters percentages and the tool looks through each.

Privacy: computed in the browser from public holdings data; nothing stored on the server in v1. Shareable through an encoded URL.

<bold>A3. Overlap and compare (2–4 schemes).</bold> Beyond a single overlap %:

| Measure | What it tells you |

| Weight overlap = Σ min(wₐ, wᵦ) | Share of money in the same stocks; the honest overlap number |

| Common-count overlap | Shown, but secondary; easy to misread |

| Overlap by sector and by index bucket | Where they agree (for example, both overweight banks) and where they diverge |

| Unique bets on each side | Top holdings only one fund owns, with weights |

| Active share vs Nifty 200, and vs each other | Is either fund a closet index? Do they differ from each other? |

| Correlation of active weights | Whether both bet the same way against the index, even with different stocks |

| Overlap over 12–36 months | Converging or diverging funds |

| Combined-portfolio diversification | If you split 50/50, what is the combined active share and the effective number of stocks? |

<bold>A4. Decision metrics that differ from fund to fund.</bold> These help choose one fund over another using holdings, not past returns:

<bold>Turnover from holdings:</bold> min(buys ₹, sells ₹) / average AUM, monthly and over 12 months.

<bold>Conviction and patience:</bold> median months held for the top 20; share of active bets held for 12+ months.

<bold>Hit rate of new buys:</bold> stocks added (NEW or ADD over 20%) that beat the Nifty 200 over the next 3, 6 and 12 months.

<bold>Holdings-based attribution (Brinson):</bold> monthly return split into allocation, selection and interaction against Nifty 200 weights.

<bold>Crowding:</bold> the share of a fund's portfolio in stocks most NPS funds hold, and how often it trades with or against the herd.

<bold>Style drift:</bold> month-to-month change in index buckets, sectors and concentration.

<bold>Debt:</bold> modified duration, yield to maturity, rating mix, issuer concentration, central/state/corporate split for C and G.

Rule for every fund-vs-fund number: show the sample size and history length beside it. A fund with 24 months of data never gets a 5-year metric.

## Correctness rules

Every number shown to users is defined once here, computed in SQL or Python in the pipeline, and covered by a test with a hand-checked fixture.

<bold>C1. Value comes from quantity × price, not AUM × weight.</bold> Use the disclosed market value where given. Otherwise use quantity × the month-end NSE close. AUM × weight is a fallback flagged as "estimated".

<bold>C2. Split each change into trading and price movement.</bold> For holding i between months t−1 and t, with q = quantity and P = month-end price:

Corporate actions (splits, bonuses, mergers, demergers) adjust qₜ₋₁ before the diff, using a corporate-actions table. Otherwise a 1:5 split shows as a fake 400% buy.

<bold>C3. Split weight change into active and passive.</bold> The passive weight is what the weight would have been with no trading. rᵢ is the stock's return and rₚ the scheme's return for the month:

The popup shows both: "+1.64 pp, of which +1.60 pp traded, +0.04 pp price".

<bold>C4. Minimum-base rule for % changes.</bold> If the previous weight is under 0.05% of AUM, or previous shares are under 1% of current shares, show "NEW (from negligible)" with the absolute change. Never show a 6-digit %. Thresholds are configurable.

<bold>C5. Status labels.</bold> NEW (absent or zero last month), EXIT (zero or absent this month), ADD / TRIM (|Δq| ≥ 5%), HOLD (|Δq| < 5%), REENTRY (held before, absent last month).

<bold>C6. Derivatives and net positions.</bold> Futures, options and short legs are stored as their own positions, linked to the underlying instrument. Show both gross and net exposure. (Guessing: rare in NPS, common in mutual funds, which are in the future scope.)

<bold>C7. Same month only.</bold> Never mix months across pension funds. Every screen shows each scheme's as-of date. Cross-PF aggregates use the latest month in which all PFs have published, and say so.

<bold>C8. Reconciliation gates.</bold> A file loads only if:

weights sum to 100% ± 0.5%;

Σ market value is within 1% of reported AUM;

at least 98% of rows by value map to an instrument;

the month is new or a declared restatement.

A file that fails goes to quarantine, with an alert.

## Architecture

Only the worker writes. The API and web read precomputed marts, so pages stay fast and every number has one definition.

| Layer | Choice | Why |

| Scraping | Python 3.12, httpx; Playwright only for JS-rendered pages | Fast by default; a browser only where it's needed |

| Parsing | python-calamine, openpyxl, pdfplumber, camelot | Covers XLSX and text-based PDFs |

| Compute | SQL materialised views; Python (polars) for attribution, rolling and overlap | Logic sits next to the data and is testable |

| API | FastAPI, SQLAlchemy 2 / asyncpg, Pydantic | Typed, auto-generated OpenAPI docs |

| Web | Next.js (App Router, TypeScript), TanStack Table (virtualised), Apache ECharts, shadcn/Radix + Tailwind, Floating UI for popovers | Large fast tables; ECharts does treemap, sunburst and Sankey natively |

| Tests | pytest with golden files per PF layout; Playwright end-to-end for UI | A parser change can't silently change numbers |

<bold>Design system (the "more aesthetic" part):</bold> light and dark themes from one set of tokens, tabular numerals in every number column, an Indian-format toggle (lakh/crore vs K/M/B), one accent colour plus semantic green/red only for gains and losses, sticky headers and first column, 32 px dense rows with a comfortable mode, and keyboard shortcuts (/ to search, j/k to move between rows, c to compare).

<bold>Repo layout</bold>

## Database

<bold>Use one PostgreSQL 16 database. No TimescaleDB, no NoSQL, no separate warehouse.</bold> The data is small. Holdings for about 150 schemes × about 150 rows × 12 months come to roughly 270k rows a year (Guessing). NAVs for 282 variants × 250 days are about 70k rows a year. Ten years of everything fits in under 2 GB. Postgres with good indexes and materialised views answers every screen in under 50 ms. DuckDB can read the same data later for ad-hoc research.

<bold>Schemas (layers)</bold>

| Schema | Holds | Written by |

| <code>ref</code> | Pension funds, schemes, variants, instruments, issuers, sectors, index membership (point-in-time), corporate actions, daily prices | Reference loaders |

| <code>raw</code> | One row per fetched file: URL, SHA-256, fetched_at, storage path, HTTP status | Scrapers |

| <code>stage</code> | Parsed rows exactly as in the file, plus parser version and file id | Parsers |

| <code>core</code> | Clean, validated facts: <code>nav_daily</code>, <code>holding</code>, <code>scheme_month</code> (AUM, as-of date, status) | Normaliser |

| <code>mart</code> | Materialised views: <code>holding_change</code>, <code>scheme_month_summary</code>, <code>bucket_exposure</code>, <code>stock_ownership</code>, <code>scheme_metrics</code>, <code>overlap_pairs</code> | Compute job |

| <code>app</code> | Saved screens/rules, alert subscriptions (v2) | API |

<bold>Core tables (key columns)</bold>

<code>ref.instrument(instrument_id, asset_type, sub_type, name, isin NULL, nse_symbol NULL, issuer_id, sector_id, coupon NULL, maturity NULL, rating NULL, underlying_instrument_id NULL)</code>

<code>asset_type</code> values: equity, equity_future, equity_option, gsec, sdl, tbill, corp_bond, cp, cd, treps_repo, mf_unit, etf, reit, invit, aif, gold, cash_nca.

<code>ref.instrument_alias(source, raw_name, raw_isin, instrument_id, confidence, reviewed_by)</code>: maps every raw name or ISIN to a canonical instrument, with a review queue for anything unmatched.

<code>ref.index_membership(index_code, instrument_id, valid_from, valid_to)</code>: point-in-time membership for Nifty 50, Next 50, Midcap 150, Smallcap 250 and Nifty 200.

<code>core.holding(scheme_id, month, instrument_id, leg, quantity, market_value, pct_aum, source_file_id)</code>, primary key (scheme_id, month, instrument_id, leg).

<code>core.nav_daily(variant_id, date, nav)</code>, primary key (variant_id, date).

<bold>Rules:</bold> facts are immutable. A restatement inserts a new version with <code>superseded_by</code>, so the history of what was shown stays reproducible. Migrations use Alembic. Back up nightly with <code>pg_dump</code> to object storage, keeping 30 daily and 12 monthly copies.

## Ingestion and scraper schedule

<bold>Scrapers run on a schedule, poll more often than the data changes, and load only files whose SHA-256 is new.</bold> Polling daily costs nothing, and the hash makes reruns safe. Publication times below are guesses; Phase 0 confirms them from file timestamps.

| Job | Source | Schedule (IST) | Notes |

| NAV daily | npstrust.org.in/nav-report-excel | 22:00 daily, retry 08:00 | Also rebuilds the scheme/variant list (new MSF schemes) |

| NAV history backfill | npstrust.org.in/scheme-wise-nav-report-excel | Once, then monthly check | Cross-checks against npsnav for gaps |

| Equity prices | NSE bhavcopy (end of day) | 19:30 trading days | Needed for C1–C3 |

| Portfolios | 11 PF disclosure pages | 08:30 daily on days 1–20 of the month, then weekly | Adapter per PF; Playwright only where a page needs JS |

| NPS Trust monthly scheme PDFs | npstrust.org.in/archive/scheme-return | Weekly | Benchmark returns and AUM to cross-check |

| Index constituents | NSE index pages | Weekly; extra runs on rebalance months (Mar, Sep) | Point-in-time membership |

| AMFI market-cap list | AMFI | Weekly check; changes Jan and Jul | Large/mid/small labels |

| Corporate actions | NSE corporate actions | Daily | Splits, bonuses, mergers |

<bold>Parsing.</bold> One adapter class per PF and file layout, chosen by a fingerprint (header row, sheet names, PDF text markers). Tools: <code>python-calamine</code> / <code>openpyxl</code> for XLSX, <code>pdfplumber</code> (with <code>camelot</code> as fallback) for PDFs. When a layout is unknown, the file is quarantined; never guess. An LLM extraction fallback is possible later, but its output must pass the same C8 gates and a human review.

<bold>Monthly flow.</bold> When a scheme's month passes C8, the compute job refreshes that scheme's marts. When all PFs for a family are in, the cross-PF marts refresh and a "month complete" note is posted.

<bold>Operations.</bold> Every run writes to <code>ops.run</code> (job, start, end, files seen, new, loaded, quarantined, errors). Alerts by Telegram or email cover any failure, a quarantined file, a PF still missing after day 15, and an unmapped value above 2%. An admin page lists the quarantine and unmapped-name queues with one-click mapping.

## Hosting

<bold>Run everything locally first with Docker Compose, then deploy the same compose file to one server in India.</bold> Splitting it across separate managed services is not worth the cost or complexity at this data size.

<bold>Local (day 1).</bold> <code>docker compose up</code> starts five services:

<code>db</code>: Postgres 16 with a data volume;

<code>minio</code>: S3-compatible raw-file store;

<code>worker</code>: Python with APScheduler running the job table above, plus Playwright with Chromium;

<code>api</code>: FastAPI;

<code>web</code>: Next.js.

A <code>make backfill</code> target loads history, and a seed dump lets a new developer start in 5 minutes.

<bold>Production (Phase 2 onward)</bold>

| Piece | Choice | Why |

| Server | One 4 vCPU / 8 GB VM in a Mumbai or Bangalore region (AWS Lightsail, DigitalOcean BLR) | Indian government and PF sites may block or slow foreign IPs (Guessing); low latency for Indian users |

| Reverse proxy | Caddy (automatic HTTPS) | Simple config |

| Raw files and backups | Cloudflare R2 or S3 | Cheap, durable, off-box |

| CDN | Cloudflare in front of web and API | Holdings change monthly, so cache API responses for hours, with cache busting after each load |

| Monitoring | Uptime check + Telegram alerts + Sentry | Covers jobs and front end |

| Cost | Roughly ₹3,000–6,000 per month (Guessing) | Server + storage + domain |

<bold>Scaling path:</bold> move Postgres to managed (RDS or Neon) when backups or uptime start to matter, and move the web app to Vercel if traffic grows. The worker stays on a server in India because of the scraping.

## Roadmap

Each phase ends with a gate that has to pass before the next starts. Effort assumes 1–2 engineers (Guessing).

<bold>Phase 0: data spike (1–2 weeks).</bold> Download the latest 3 months of portfolios for every PF and scheme family. Output a coverage matrix showing, per PF, the format, whether ISIN and quantity are present, the publication day, how far back history goes, and any blocks. <italic>Gate:</italic> the matrix is complete for 11 PFs, and we decide whether it takes 6 or 12 weeks to write the parsers.

<bold>Phase 1: NAV and screener (3 weeks).</bold> Compose stack, NAV jobs, scheme/variant master, returns and ranks, screener page F1. <italic>Gate:</italic> returns match NPS Trust's published figures to 2 decimal places for 20 sampled schemes.

<bold>Phase 2: holdings tracker (6–8 weeks).</bold> Parsers for all PFs (E Tier I first, then C, G and MSF), instrument master and alias queue, C1–C8 rules, tracker F2–F5. <italic>Gate:</italic> 3 consecutive months load with no manual fixes, and 50 hand-checked popups match the source files.

<bold>Phase 3: analytics (4–5 weeks).</bold> Index buckets A1, allocation visuals F6, look-through A2, overlap A3. <italic>Gate:</italic> bucket weights reconcile to 100%, and overlap is symmetric and matches a spreadsheet check.

<bold>Phase 4: decision metrics and API (4 weeks).</bold> A4 metrics, public read-only API with keys, saved screens and alerts. <italic>Gate:</italic> API docs published; alerts fire on a replayed month.

<bold>Later:</bold> mutual funds through the same model (derivative legs, AMFI data), a multi-fund look-through combining NPS and mutual funds, and a separate MF overlap page.

## Open questions

Who is v1 for: subscribers choosing a fund, or market watchers following flows? This sets the home page.

How far back to backfill holdings? Each extra year adds parser work for older layouts.

Commercial or free? npsnav restricts commercial use of its API; we build our own NAV pipeline from NPS Trust either way.

Check each PF site's terms of use before scraping in production (not legal advice).

Is Max Life's portfolio disclosure available? It is missing from NPS Trust's disclosure links.