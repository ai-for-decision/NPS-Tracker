# Decisions

## 2026-11-24: Repo root is this folder, not `nps-tracker/`
- **Choice:** the layout in CLAUDE.md §10 lives directly in `/Users/japary/AI4DI/NPS`.
- **Why:** CLAUDE.md is already here and is read from the repo root.
- **Alternative:** a nested `nps-tracker/` folder (would hide CLAUDE.md from sessions started in it).

## 2026-11-24: Node 22 from the official tarball
- **Choice:** nodejs.org tarball, SHA-256 verified, in `~/.local/opt/node`.
- **Why:** no Homebrew, no admin rights; a single folder is easy to upgrade or remove.
- **Alternative:** nvm/fnm (more moving parts for the operator).

## 2026-11-24: TLS via the OS trust store (`truststore`)
- **Choice:** the polite HTTP client verifies certificates with macOS's trust store.
- **Why:** LIC's site serves an incomplete chain; the OS store completes it as browsers do. Verification is never turned off.
- **Alternative:** `verify=False` (rejected: unsafe), or pinning the missing intermediate (brittle).

## 2026-11-24: Typer CLI installed as a uv tool
- **Choice:** `uv tool install --editable .` so `nps` is a normal command and picks up code changes.
- **Why:** the operator should type `nps doctor`, not `uv run ...`.

## 2026-11-24: Migrations are self-contained
- **Choice:** Alembic revisions define their tables inline instead of importing `nps/db.py`.
- **Why:** an old migration must not change when the live schema changes.

## 2026-11-24: Bot walls and blocks are reported, never bypassed
- **Choice:** doctor marks 403s and bot-protection redirects (e.g. Radware on Kotak) as failures. No browser-UA spoofing, no challenge solving.
- 24 Nov 2026 re-check: robots.txt/sitemaps of SBI, UTI, Kotak, HDFC PF, Tata, HDFC MF, Edelweiss expose no portfolio files; Internet Archive has none for the four PFs. Kotak never let a request through (earlier note corrected).
- **Why:** CLAUDE.md rule 7.
- **Open:** how to get HDFC, Kotak and NSE data; see the M0 gate report.

## 2026-11-24: NAV series for new share classes follow NPS Trust's joined history
- **Choice:** a GS/DIRECT code's series = its own NAVs from its first date, preceded by the old code's NAVs (`variant_link`, detected from NPS Trust's own history file, not hardcoded). Returns that start before the link are marked † in the UI.
- **Why:** this is exactly what NPS Trust publishes and computes its returns from, and the new codes start at the old code's NAV.
- **Alternative:** show no 1Y+ returns for codes launched 1 Apr 2026 (honest but useless for 8 months).

## 2026-11-24: POP codes' Apr–Nov 2026 gap is left empty
- NPS Trust's history download doesn't return POP codes after 31 Mar 2026. We don't fill it. 1W–6M returns for POP codes show "—" until the daily file has collected enough days; 1Y+ work because both end points exist.
- **Open:** PF websites may publish POP NAV history (check in M2), or npsnav.in (non-commercial terms) as a cross-check only.

## 2026-11-24: Return convention = NPS Trust's
- ≤1Y absolute; >1Y CAGR on actual days: (end/start)^(365/days) − 1. Verified against NPS Trust's published 3Y figure (9.69% vs 9.70% with 1/years).
- Start NAV: on the target date or the last NAV before it, at most 10 days back; otherwise "not enough history".

## 2026-11-24: Money and NAV stored as integers
- NAV as `nav_e6` (× 1,000,000), returns as `ret_e4` (% × 10,000). Exact in SQLite and Postgres; no floats stored.

## 2026-11-24: Web is a static Next.js export served by FastAPI on one port
- **Choice:** `nps serve` serves API and web together on 127.0.0.1:8000 (dev mode still uses :3000 with a proxy).
- **Why:** one process, works offline, nothing to keep running for the web app.
- **Alternative:** a Next.js server on :3000 alongside the API (two processes).

## 2026-11-24: shadcn/ui and row virtualisation deferred
- 263 rows render well under the 100 ms filter budget without virtualisation; plain Tailwind is enough for one page. Revisit when the tracker page (M3) needs dialogs/popovers.

## 2026-11-24: Schema lives only in migrations
- `nps/db.py` reflects tables from the database; there is no second hand-written copy to drift.

## 2026-11-24: M3 PFs = LIC + Aditya Birla (operator's choice at the M2 gate)

## 2026-11-24: Month-end prices come from the PF files themselves
- **Choice:** P = disclosed market value ÷ quantity. No NSE needed for C1–C3 in M3 (NSE blocks us anyway).
- **Exits:** a stock that left the file has no price in it; use the price implied by another loaded scheme holding it on the same statement date (`price_source = other_pf:<pf>`), else last month's price, marked **estimated** and listed in the verify report.
- **Alternative:** NSE/BSE bhavcopy (blocked for automated clients).

## 2026-11-24: Weights shown = value ÷ AUM; disclosed weights kept for checks
- Display and C3 use value / GRAND TOTAL so one bad weight cell can't distort the tracker. Disclosed weights are stored (`pct_aum_e6`) and drive the C8 weight gate.

## 2026-11-24: Scheme return r_p for C3
- NAV return between the two statement dates from the POP variant, else DIRECT, else GS; a new class uses its predecessor's NAV before its launch (same joined history as the returns).

## 2026-11-24: Corporate actions must cite a source
- `corporate_action.source_url` is required; split/bonus/merger/ISIN-change adjust q_{t-1}. None entered: the Tata Motors demerger predates the loaded window (both entities held unchanged Mar–Oct 2026).

## 2026-11-24: Unrecognised instruments are kept, not dropped
- Stored as `unclassified`, shown in the tracker and verify report, and counted as unmapped for the 98% gate. Explicit ISIN rules: 01 equity, 04 preference (name check), 25 REIT/InvIT (name check), INF mutual fund.

## 2026-11-24: C8 weight gate may pass when the gap is explained (operator decision)
- **Problem:** Aditya Birla's Sep/Oct 2026 files show the TREPS row at 0.0% weight while holding ₹29.99 Cr (Oct); disclosed weights sum to 98.33% / 99.05%. Value ÷ AUM is 0.95% and the file's own Sub Total B agrees.
- **Choice (operator: "Yes, load with flag", 24 Nov 2026):** a sheet whose disclosed weights miss 100% ± 0.5% still loads if at most 3 rows disagree with value ÷ AUM (by > 0.01 pp) and replacing just those rows' weights brings the sum within tolerance. All other gates must pass. The month is marked "loaded with flag", the rows are listed in the verify report, tracker banner and popup. Disclosed weights are stored unchanged.
- **Still quarantined:** more than 3 disagreeing rows, missing rows (value ≠ AUM), unmapped value, duplicates, odd dates.
- **Effect:** Aditya Birla Sep and Oct 2026 loaded (flagged, row 94 / row 91). Previously quarantined files are re-checked on the next run; their old reasons stay in the quarantine log, resolved.

## 2026-11-24: Widen to every reachable PF (operator: "finish all open and suggested items")
- ICICI (JSON API → 15-min S3 link), DSP (AJAX POST list; `X-Requested-With` header, as the site's own script sends), Axis (WordPress JSON API) added. All E Tier I months Mar/Apr–Oct 2026 load with 100% value = AUM.
- Parser rules added (all deterministic, tested): plain "Total" rows are totals; a row with no name and no ISIN is never a holding (zeros = filler, non-zero = unlabelled subtotal; value gate backstops); headings printed with zero amounts are headings; full month names in dates.
- **PENDING REVIEW — same-price duplicate lots:** ICICI lists Bagmane Prime Office REIT on two rows (10,000,050 + 378,188 units, both ₹103.39) in May/Jun/Aug. Same ISIN at the same per-unit price (≤0.01% apart) is combined into one holding and the month is flagged; duplicates at different prices still quarantine.
- ICICI July 2026: their API returns no file — reported as missing, not filled.

## 2026-11-24: MSF categories are our grouping of NPS Trust's published equity bands
- Source: npstrust.org.in/msf-asset-allocation (20 schemes). Equity-oriented (min ≥ 80%), Debt-oriented (max ≤ 25%), Flexible (0–100%), Hybrid (rest). Shown as such in the UI.

## 2026-11-24: Market-cap buckets from AMFI, point in time
- AMFI half-yearly list (SEBI 6 Oct 2017: ranks 1–100 large, 101–250 mid, rest small). A holdings month uses the newest list whose period ended before that month began.

## 2026-11-24: Overlap and metrics definitions
- Overlap = Σ over shared securities of min(weight A, weight B); cash/TREPS/NCA/un-itemised MF excluded. Top-10 weight, HHI (Σ w%²), cash weight, turnover = min(buys, sells) ÷ average AUM for the month (from flow ₹).
- Same-month only, and NPS and mutual funds are never mixed (universe switch).

## 2026-11-24: Mutual-fund small-cap demo (scope extension requested by operator)
- 36 small-cap funds per AMFI NAVAll; AMC page links from AMFI's Portfolio Disclosure directory. Recon: 5 loaded (Nippon India, Helios, Baroda BNP Paribas, Quantum, Groww), 7 static but no adapter yet, 22 need JS/API discovery, 2 blocked (HDFC, Edelweiss).
- Stored in the same tables (fund-manager ids `MF…`, variant codes `MF<AMFI code>`), so tracker/popups/rules/overlap/metrics work unchanged.
- MF parser: sheet chosen by scheme name; value unit read from the header (₹ lakh/crore); weights fraction vs percent decided by the file's own GRAND TOTAL.
- ISIN check digit (ISO 6166) now required for a code to count as an ISIN: Groww's made-up 'INTREP…' TREPS codes fall back to the name. All real ISINs in loaded PF files still pass.
- **PENDING REVIEW — NAV source:** MF NAV history from mfapi.in (free mirror of AMFI; AMFI's own history download is no longer a file). Each load is checked against AMFI NAVAll for the latest date; a mismatch blocks the load; if the mirror lags (Quantum on 23 Nov) AMFI's NAV is used for that day and a warning is logged.
- Gaps reported, not filled: Nippon July 2026 not on its page; Baroda BNP's page lists only the latest month.

## 2026-11-24: Tata Pension Fund still unavailable
- Page served with HTTP 502; document API returns 404 ("Cannot GET /api/documents"); responses are encrypted client-side when it works. Re-checked 24 Nov evening.

## 2026-11-24: Inbox folder for sites that block automation (operator decision)
- **Choice:** for Kotak (and SBI, UTI, HDFC, Tata) the operator saves the monthly file into `~/NPS Inbox`. A macOS LaunchAgent (`nps inbox install`) watches the folder and runs `nps ingest`: the fund is identified from the file's own "Name of the Pension Fund" label, the file is kept in the raw store, parsed, gated (C8), loaded, moved to `processed/` (or `needs-attention/` with a note) and a desktop notification is shown. `nps run daily` also empties the inbox.
- **Why:** these sites block automated clients; disguising the tool is ruled out (CLAUDE.md rule 7). This relaxes "the operator never downloads anything" for these funds only.
- **Verified:** Kotak Oct 2026 dropped in → loaded 4 s later by the watcher, 52 lines, Σ value = AUM.

## 2026-11-24: Holding categories and the cap-mix popup
- **Categories (fixed rules):** equity & preference → Equity; REIT/InvIT units → REIT / InvIT; fund units whose name has gold/silver → Gold & silver ETFs; liquid/overnight/money-market/T-bill → Liquid & overnight funds; other fund units → Equity ETFs & funds; TREPS/cash/NCA → Cash, TREPS & NCA. Used by the tracker's grouped view and the overlap page's mix (one function, `nps.api.holdings.category`).
- **Cap-mix detail as labelled bars, not 3D:** the operator asked for a 3D view; CLAUDE.md §12 rules out 3D charts, and 3D distorts small slices (the very ones that were hard to see). The popup lists every slice with its own bar, % and ₹; the mini bar gives every non-zero slice a visible minimum width.

## 2026-11-24: Company totals across months, look-through amounts, first-month status
- **Like-for-like totals:** a company's total shares across all funds jump when a fund's file is missing one month (ICICI July) or arrives late (Kotak). The headline change uses only funds loaded in every month shown; the all-funds total is shown underneath with "n/m funds". Alternative (plain totals) rejected: it reports loading gaps as buying.
- **Look-through holds your amounts fixed** across months, so month-to-month changes show what fund managers did (trading plus price drift), not your own contributions. Months used are those in which every chosen scheme is loaded (C7); skipped months are named.
- **No previous month → status NA**, never NEW/HOLD: with nothing to compare, "new" would be a guess (rule 2).
- **Carets** compare share counts (manager action), not value or weight (which move with prices). In the look-through, where shares mean nothing across funds, they compare % of your money.

## 2026-11-24: Nifty sectors without NSE (operator asked for Nifty sector grouping)
- **Problem:** niftyindices.com stalls and nseindia.com resets connections from our identified script; we do not disguise it (rule 7). See `sources/nse_indices.yaml`.
- **Choice:** two sourced tiers, basis always shown. (1) *Index member*: the stock is in the month-end holdings of an ETF / index fund tracking that Nifty sector index (Nippon, Groww files we already fetch; SEBI makes them disclose fully). Newest month's list is used; Nifty PSU Bank and Private Bank roll into Nifty Bank; if in several, a fixed priority applies (Financial Services last). (2) *By industry*: otherwise SEBI's uniform industry from MF disclosures maps through one fixed table (`nps/compute/sectors.py`) to the Nifty sector covering it (Diversified FMCG → Nifty FMCG, Finance → Nifty Financial Services, Power → Nifty Energy…). Industries no Nifty sector index covers keep plain names (Capital Goods, Construction & Materials, Telecom, Consumer Services & Retail, Textiles, Transport & Services, Diversified & Others). (3) No disclosure → "Sector not known", never guessed.
- **Why not the PF files' NIC codes:** spelled differently per fund and coarser; SEBI's MF list is uniform and maps cleanly. Coverage today: 100% of NPS and MF equity value.
- **Caveat:** an ETF can briefly hold non-constituents (e.g. demerged shares — Nifty Metal ETF held 19 lines in May, 15 since). Only the newest list is used for grouping.
- **Industry spellings** are compared case-blind ("Banks" = "BANKS"); 1 real disagreement across AMCs, resolved by majority, reported by the job.
- **Tracker default sort:** latest month's weight, largest first (operator request). Layouts: Consolidated, By category, By sector.

## 2026-11-24: Mutual funds at scale (operator request: 7 categories x 22 AMCs)
- **Universe is data, not code:** `sources/mf_universe.yaml` lists categories (Focused, LM, Flexi, Mid, Small, Innovation = thematic funds named "innovation", Multi = Multi Asset Allocation) and AMCs; schemes and their Direct-Growth AMFI codes are resolved from AMFI NAVAll.txt on every run (old and new SEBI category headers both matched). 132 funds across 25 AMCs today.
- **Adapters per AMC** (all-schemes workbook / zip / one file per scheme / the page's own list call). Sites whose robots.txt forbids the file path (Axis, Kotak, Canara Robeco) go to the manual inbox, never worked around. Status per AMC: `sources/mf_amcs.yaml`.
- **Multi-asset rules (new):** ISIN classes for government securities (IN0-IN8), partly-paid equity (IN9..01), bonds/CP/CD/PTC (INE 07/08/14/15/16/D*), InvIT (23), foreign stocks and funds (any valid non-IN ISIN); futures / options / swaps / ETCDs are **separate legs** named long or short; physical gold/silver in a commodities section is its own class.
- **Derivative basis:** files differ in whether their GRAND TOTAL counts derivative legs (all / none / all but short hedges). The gate tries those three in order, uses the first that reconciles (100% ± 0.5%, value ±1%), records it on the file, flags it; the tracker's reconciliation follows the same basis. No totals are changed.
- **Mixed units in one sheet** (Groww writes futures weights in %): a row whose weight is exactly 100x its value / AUM is read as % and the month is flagged.
- **Cash lines / same-name contracts** listed twice are added together and flagged (Nippon's two "Cash Margin" rows; DSP's two "Gold ETCD" expiries).
- **Months before a fund's first NAV** are reported as "not launched", not quarantined (Quantum Flexi Cap: first NAV 10 Sep 2026).
- **NAV history** from mfapi.in once per fund (checked against AMFI), then AMFI's own daily NAV - no daily re-download of full histories.
- **Rebuild:** MF holdings were re-derived from the raw store after the rules changed (`nps/jobs/mf_rebuild.py`; DB backed up first as `data/nps.db.bak-pre-mf-scale`). NPS data untouched.

## 2026-11-24: Remaining AMCs - automate or inbox
- **Automated:** Bank of India (the page's ASMX call), PGIM (its disclosure API), HSBC (plain links), AlphaGrep (its CMS API). All are the sites' own public list calls, made with our identified client.
- **Inbox only (7):** Axis, Kotak, Canara Robeco, Bajaj Finserv, Trust (robots.txt forbids the list or file path); ICICI Prudential (session token) and Bandhan (API key + encrypted requests). Working around robots.txt, tokens or encryption is out of bounds (rule 7). These AMCs are registered as `mode="inbox"`: their funds, NAVs and peer groups are set up from AMFI, and a file saved into `~/NPS Inbox` is matched to the fund by its sheet title and loaded through the same gates.
- **More layout rules** (all general, tested on real files): 'Name of  Instrument' (double space), 'Percentage to Net Assets', 'Total Net Assets as on ...' as the grand total (HSBC), 'Gross Total (A)+(B)' is a total, REPO / Reverse Repo are TREPS-like, 'Margin amount' and short bank deposits are cash.

## 2026-11-30: Video content pipeline
- **The AI writes words; numbers come from the DB.** Speech-to-text garbles figures ("15.7 74%"), so the fact sheet is built from the database and every number in the output is checked against it or the transcript. Untraced numbers are listed for the operator, never silently fixed. Alternative (let the model read numbers from the transcript): rejected, it would publish caption errors.
- **Mentions are plain whole-word matching** of DB names + glossary aliases, no AI, so the "jump to" index is repeatable and each hit can be checked. Single-word short names only when distinctive (not a dictionary word, not shared by two companies).
- **No API key needed:** without credentials the same request is written to a file to paste into claude.ai; `render` treats a pasted reply exactly like an API reply.
- **Compliance flags** (opinions about named funds) are listed with neutral rewording; the operator decides. The channel describes what funds did, it does not advise.

## 2026-11-30: Content studio lives in the tracker app (operator: "local first, then GitHub")
- **Choice:** a page in the existing app (`nps serve`), not a separate site or a hosted service. It needs the local fund database, works offline except for the Claude step, costs nothing, and goes to GitHub with the code. Hosting for a team is the M6 work (server, logins, API key), later.
- **Claude step stays copy-paste by default:** no API key on this Mac; the page shows the same steps a person would follow. With credentials it calls the API directly.
- **Results stay files** in `reports/content/<month>-<title>/` (no new tables): the CLI and the page read the same folders, and nothing in the DB changes.
- **Longest name wins in mention matching** (e.g. "Bank of Baroda" is the stock, not the Baroda fund). Topics never block a name.

## 2026-11-30: Shared data on a `data` branch; Codespaces; refresh trial on GitHub
- **Data travels separately from code.** The database (80 MB, 12.5 MB compressed) is never committed to `main`: GitHub warns above 50 MB per file and every monthly copy would stay in history forever. A separate `data` branch holds one parentless commit, replaced on each publish. Alternatives: Git LFS (quota and billing per download), GitHub Releases (needs a token or the gh tool on the Mac), committing to main (repo grows ~80 MB a month).
- **The shared copy is public** (the repo is public, operator's choice). Personal tables are emptied before export; the rest is derived from public fund disclosures. Raw source files are not shared.
- **Pull never replaces an original.** A database without `.data_version` was not downloaded, so `nps data pull` refuses unless `--force`. This keeps the Mac's database the source of truth until the GitHub refresh is proven.
- **CLAUDE.md section 3 says scrapers run on the operator's laptop** because cloud sandboxes couldn't reach the NPS sites. GitHub's runners are a different network, so this is tested, not assumed: a manual workflow reports reachability per source (`nps doctor`) and runs the normal daily job. Only after the operator reviews it does it publish or get a schedule. Sources that block GitHub stay on the Mac; fund houses that forbid automated downloads stay manual everywhere (rule 7).


## 2026-11-30: Live annotator: placeholder speech, own branded cards, drafts in GitHub issues
- **Speech recognition is a placeholder** (operator's choice for this demo): type / paste, or replay the October captions. A real recogniser (Whisper or another open-source model, run locally) plugs in as one more `SpeechSource` streaming `{t, text}` from 127.0.0.1; nothing else changes. Alternative (the browser's own speech API): sends audio to Google / Apple, rejected for now.
- **Post images are our own branded cards, not screenshots of RupeeVest or NSE pages** (operator's choice): their pages are their content and design; our cards carry only numbers from the funds' public disclosures, via our database.
- **Posts are drafts in GitHub issues, never auto-published.** One issue per session; the operator edits and posts by hand. Nothing in the routine has social-network access.
- **The annotator only reads and marks the page you are viewing.** No crawling, navigation, clicks or requests to RupeeVest / NSE (CLAUDE.md rule 7). It talks only to `nps serve` on the same computer; CORS is open to those two sites on `/api/annotate/` only, and saves must be JSON so an ordinary web form elsewhere cannot write sessions.
- **Card numbers are re-read from the database when posts are made**, not taken from the session file: the log keeps what was shown live, but an edited or stale log can't put numbers on a card (differences are reported).
- **Fonts bundled** (Inter, SIL Open Font License) so cards look the same on the Mac and in the cloud and the ₹ sign always renders.
- **Routine at 08:42 IST, not 09:00:** scheduled runs at the top of the hour queue behind everyone else's; 08:42 has drafts ready by 9.

## 2026-11-30: "Try an example" waits for the scheme list instead of the test waiting
- **Choice:** disable the button until `/api/holdings/schemes` has loaded (the page fix), rather than adding a wait for that request in the e2e tests.
- **Why:** the bug is in the page. A person clicking quickly got an empty form with no message. A test-only wait would hide it.
- **Alternative:** apply the example unfiltered and filter it once the list arrives (more state to keep in sync for no visible gain).

## 2026-11-30: Twelve post styles, one layout, numbers never hand-drawn
- **Styles change materials, not content:** every style draws the same layout and order of information, so choosing a look can never change what a post says, and the morning drafts' text fits any of them.
- **Numbers always in Inter (tabular digits), also in Pencil, Marker and Watercolour:** handwritten digits read as approximate and are easy to misread (1/7, 3/8); these are exact disclosure figures. The hand-drawn feel goes on frames, labels, badges and backgrounds. Alternative (handwriting everywhere) rejected for that reason.
- **WCAG AA contrast (4.5 : 1) for every text colour, tested per style**, and status always in words: cards are read on phones in sunlight and by colour-blind viewers.
- **Decoration only in text-free strips** (under the header, side margins): sparkle, confetti and lights never sit under text.
- **Festive style uses a marigold garland, string lights and confetti**, no religious symbols, so it fits Diwali, New Year or any celebration.
- **Default style in `content/post_style.yaml`** (a file in the repo, not the database): the cloud routine reads it from `main`, and a change is visible in git history.

## 2026-11-30: Card editor edits words and choices, never numbers; brand accent adapted per style
- **Editable:** words on the title and closing cards, which cards and their order, display names, which funds a holding's card shows. **Not editable:** every number, the status, which fund holds what, the source line and the disclaimer. Reason: one typo or a "rounded for effect" figure would go out under the channel's name; the channel is not SEBI-registered and every figure must trace to a disclosure (CLAUDE.md rule 2). The edits file has no field for a number, typed numbers must already be card numbers, and a display name must share a word with the disclosed name.
- **Edits live in `content/edits/<session>.json`, separate from the session log and the generated folder,** so regenerating never loses them and the 9am routine applies the same edits (they reach GitHub with `nps annotate publish`).
- **Brand accent: same hue, adjusted lightness per style** to keep 4.5 : 1 contrast. Alternative (use it only where it already passes) left a typical brand red out of 10 of 12 styles.
- **Square uses a compact layout; Story reuses the portrait card with free space above and below** (Instagram covers roughly the top and bottom 250 px with its own buttons), rather than three separate designs per style.

## 2026-12-10: How funds are scored for the videos
- **Month M's card judges the trades of month M-1.** Files say a trade happened in the month, not on which day, so inside one month buying before a rise and chasing it look the same. Alternative (judge inside the month): rejected, the answer is unknowable.
- **A trade is the weight change prices do not explain** (C3), so money flowing into a fund is not mistaken for a call. Yardstick: the category's average priced holding, each fund counting equally (by rupees, Parag Parikh alone set the Flexi yardstick).
- **Scores are "% of peers beaten"**, except Right calls and Chart timing, which are a share of traded money. Easy to say out loud and no tuning. Fewer than 5 funds: no score.
- **Non-stock holdings are judged as groups** (Gold, Silver, REITs & InvITs, Equity ETFs): quant swapping one silver ETF for another is not two calls. Cash is what is left after everything else, so futures hedges count.
- **Prices are month-end prices implied by the fund files** (median across funds; NSE blocks us). So "chart timing" is month-end only: no RSI or daily averages. Moves outside 0.67x-1.5x, or where every fund's share count changes by the same ratio, are treated as splits / bonuses / demergers and not graded.
- **Agility (how much was traded) is shown but not scored:** trading a lot is not good in itself; whether it worked is in Right calls.
- **Own NAV lookup:** month-ends on a weekend use the last NAV before it. `mart_holding_change` still needs an exact date, so its fund return is blank for such months (e.g. Oct 2026): to fix separately.
- **Overlay is one plain HTML file** served by the app; the server makes every number and sentence and the page only draws. State is in memory: restarting clears the screen.

## 2026-12-14: Hosted site: free India server, Google sign-in for anyone, separate users database
- **Choice (operator):** public site, anyone with a Google account can sign in, everything free (no domain purchase): Oracle Cloud Always Free Arm VM in India, a DuckDNS name, Caddy for HTTPS, in-app Google sign-in. Details and the setup checklist: `docs/hosting.md`. Alternatives considered: Cloudflare Tunnel + Access (needs a paid domain), Vercel/Netlify + Supabase (non-commercial limits, free database pauses after a week, Python API rewrite), Render/Koyeb/Hugging Face free tiers (sleep and wipe the disk), Cloud Run (no permanent disk), the Mac + tunnel (site down when the laptop sleeps).
- **Users' data in its own database** (`USER_DATABASE_URL`, default `data/users.db`, own Alembic chain `db/user_migrations` with version table `alembic_version_users`). Market data can be refreshed or replaced (`nps data pull`) without touching saved work. No cross-database foreign keys: saved items refer to market data by stable keys. The old user tables in nps.db are left in place, no longer read; the local user's rows were copied once on start-up (marker in `user_meta`). Departs from CLAUDE.md §8 M6 "Postgres": SQLite stays until there are many concurrent writers; the same code runs on Postgres via the URLs.
- **Sign-in:** OIDC authorisation code + PKCE + state + nonce, no extra libraries (httpx + hmac). The ID token comes straight from Google's token endpoint over TLS, which OIDC Core §3.1.3.7 accepts instead of a signature check; issuer, audience, expiry, nonce and email_verified are checked. Accounts are keyed on Google's `sub`, never merged on email. Server-side sessions (random 256-bit token, SHA-256 stored, 60 s in-memory lookup cache, last-seen written at most every 10 min). `current_user()` keeps its name; local mode still returns the local admin, so the Mac works exactly as before.
- **Roles and history:** member / editor / admin; `NPS_ADMIN_EMAILS` always admin. Every admin/editor change goes to `audit_log` (before, after, who, why); role, account switch and held-back-file decisions can be undone. Closing a held-back file records a decision only; it never loads data (rule 2).
- **Caching:** one `DataVersion` (run_log max id + finished count + in-app bumps + boot id) keys an ASGI response cache for an allow-list of market GET endpoints (never user-specific ones; never responses that set cookies), raw + gzip, ETag/304, single-flight per URL, LRU 128 MB, warmed at start-up; per-version memo of reference data (instrument master, company-search index, sector book, market-cap classes). SQLite: synchronous=NORMAL (safe in WAL), 32 MB cache, 256 MB mmap.
- **Asset classes:** one registry (`nps/assets.py`); X-ray accepts any mix; funds use the single month covering most of the money (never mixed, rule C7), others are listed as left out with the reason; shares held directly are 100% that share; crypto / gold / deposits are accepted and listed as not included yet.

## 2026-12-14 — Hosted site without a server: GitHub Pages + Firebase (replaces the Oracle plan)
- **Choice:** the public site is the static Next.js export on GitHub Pages plus every API answer saved as files (`nps site build`); a browser layer (`web/lib/hosted/`) answers `/api/...` from them. Sign-in and saved work use Firebase (Google sign-in, Firestore, free Spark plan, no card). The Mac stays the data maker (`nps run daily --publish`).
- **Why:** Oracle's free Arm servers in Hyderabad were out of capacity (11 automatic attempts) and free-only Oracle accounts can have idle servers stopped, which could take the site down for good. Static files can't run out of capacity or idle out. The operator asked for no purchases and no fragile server.
- **One definition per number:** files are the API's own answers; the browser only slices/filters them, except the X-ray and two-fund comparison, which are line-by-line copies in exact decimals. `scripts/check_site.py` compares the browser layer with the API on thousands of requests (0 differences on 14 Dec) and runs before every publish. Row order on ties is now fixed by id in the API (tracker, moves, X-ray, overlap) so both sides agree exactly.
- **Alternatives:** Oracle Pay As You Go (works with the server build; card exposure; one server), Supabase (SQL, but free projects pause after a week idle and a smaller download allowance), Cloudflare D1/Turso (need our own server-side code), Google Cloud free VM (US only, 1 GB RAM, bills past 1 GB/month traffic), Render/Koyeb/HF Spaces (sleep, lose saved data).
- **Kept:** the server build (users DB, Google OIDC, roles, admin with undo, caching) stays for the Mac and any future server.
