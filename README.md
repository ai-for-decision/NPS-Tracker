# NPS & Mutual Fund Portfolio Tracker

Tracks NPS pension funds and mutual funds: daily NAVs and returns, monthly holdings, what managers bought and sold,
which companies each fund owns, overlap between funds, sectors, and your own look-through portfolio.
Everything runs on your own computer from public data; nothing is sent anywhere.

- Every website the data comes from: **[SOURCES.md](SOURCES.md)**
- Why things work the way they do: [DECISIONS.md](DECISIONS.md) · what was built when: [PROGRESS.md](PROGRESS.md)
- Build rules for an AI coding agent: [CLAUDE.md](CLAUDE.md)

---

## Start here (10 Dec 2026)

### Monthly routine: get new data, score, record

Run these **on the Mac**, around the **10th-12th** of each month, when fund houses have published the month before.
Nothing runs by itself yet (`nps schedule` is not built), so a month you skip is a month with no new data until you run it.

| Step | Do this | Why |
|---|---|---|
| 1 | Save the files for Axis, Bandhan, Bajaj Finserv and Trust into `~/NPS Inbox` | Their sites don't allow automatic downloads, and 10 of the 22 review funds are theirs (section 5b) |
| 2 | `nps run daily` | Fetches NAVs and portfolios and recomputes everything. About 20 minutes; safe to repeat |
| 3 | `nps status` | Shows how fresh the data is and which files could not be read |
| 4 | `nps serve` | Opens the app. Go to **Fund scorecard**, then record (section 8) |
| 5 | `nps data publish` | Updates the shared copy on GitHub, for codespaces and other computers |

On any other computer, step 2 is just `nps data pull`.

### What you can do with it

| Page or tool | What it gives you |
|---|---|
| Screener | Returns and ranks for every NPS scheme, 1 day to 10 years |
| Holdings tracker | Each fund's holdings month by month, with buys and sells marked |
| Biggest moves | The largest buys and sells across funds in a month |
| Overlap & metrics | How alike two funds are, and which funds are most similar |
| Company holders | Which funds own a stock, and whether they are adding or selling |
| My portfolio | What you own underneath your funds |
| **Fund scorecard** (new) | Monthly scores and ranks, with right / wrong calls |
| **OBS overlay** (new) | Those scores on screen while you record, so there is less to edit later |
| Content studio | YouTube chapters, titles, descriptions and posts from a transcript |
| Live annotator | Highlights funds and stocks on RupeeVest as you name them |

### What was built, in order

| When | What |
|---|---|
| 24 Nov | NAVs and returns, holdings, tracker, biggest moves, overlap, company, portfolio and sector pages; mutual funds from 18 fund houses; inbox for blocked sites |
| 30 Nov | Content studio, Codespaces and the shared database, live annotator and branded post cards |
| 10 Dec | Fund scorecard, OBS overlay and RupeeVest hotkeys; fix for mutual-fund NAVs lost on days the job didn't run; November data |

### Branches to consolidate

Merge into `main` in this order:

| Order | Branch | What it adds | Expect |
|---|---|---|---|
| 1 | `fund-scorecard` | Scorecard, overlay, RupeeVest scripts, this README | No conflicts |
| 2 | `claude/confident-tesla-ojr3a1` | 12 post-card styles and the Post styles page | Clashes in notes / docs files only: keep both sides |
| 3 | `claude/serene-tesla-vrtm2u` | Small fix to My portfolio's "Try an example" | Clashes in notes files only: keep both sides |
| - | `content-pipeline-v1` | Nothing: already in `main` | Can be deleted |
| - | `data` | The shared database, not code | **Never merge** |

After each merge run `uv run pytest`.

### Known gaps

- HSBC's November file could not be read (5 funds); Baroda BNP Paribas's page showed no links.
- SBI Innovative Opportunities is not followed yet. Innovation has too few loaded funds to rank.
- Chart timing uses month-end prices only, because NSE blocks automatic downloads.
- The overlay has not been checked on screen or in OBS yet.
- SEBI limits how recent the prices in educational content may be: check the current rule before publishing scores.

---

## 1. Run it — pick ONE way

### 0. In your browser, nothing to install (GitHub Codespaces) — easiest

1. Open **https://github.com/ai-for-decision/NPS-Tracker**, sign in, click the green **Code** button →
   **Codespaces** tab → **Create codespace on main**.
2. The first time takes about 5 minutes: it installs everything, builds the pages and downloads the shared
   database. A browser tab with the app opens by itself (if not: **Ports** tab at the bottom → port 8000 → 🌐).
3. Use it like on the Mac; **Content studio** is in the top menu.
4. When you're done, close the tab. The codespace stops after 30 minutes idle; next time, open it from
   **Code → Codespaces** (starts in under a minute, and fetches the newest data by itself).

Cost: a personal GitHub account gets 120 free "core-hours" a month: about **60 hours** on the standard
2-core machine. After that GitHub charges about $0.18 an hour. Delete codespaces you no longer need
(Code → Codespaces → ⋯ → Delete); stopped ones still use a little of the free storage.

Things to know:
- The data in a codespace is the **shared copy** (see section 2): as fresh as the last `nps data publish`.
- Content studio results are kept inside that codespace. Word-list edits too: to keep them for everyone,
  commit them (Source Control panel on the left → message → Commit → Sync).

### A. On the Mac where it was built (already set up)

```bash
nps serve
```

Your browser opens at http://127.0.0.1:8000. Stop it with `Ctrl+C`.

### B. On any computer with Docker (Windows, Mac, Linux, a server)

Docker packs the app and everything it needs into one box, so there is nothing else to install.

1. Install **Docker Desktop** from https://www.docker.com/products/docker-desktop (free for personal use) and start it.
2. Get the code (see section 3), open a terminal in that folder, and run:

```bash
docker compose up
```

3. Open http://localhost:8000. The first start takes a few minutes (it builds the app); later starts take seconds.

Your data lives in the `data/` folder next to the code, not inside Docker, so stopping or rebuilding never deletes it.
To refresh the data: `docker compose run --rm app nps run daily`.

### C. On a Mac or Linux computer without Docker

```bash
./scripts/setup.sh
nps serve
```

The script installs Python (via `uv`) into your user folder and builds the web pages. It needs Node.js once;
if it is missing, the script tells you where to get it.

---

## 2. Get data onto a new computer

**Easiest: the shared copy on GitHub.** The repo's `data` branch holds the latest cleaned copy of the database
(personal tables such as saved views and "My portfolio" are emptied; everything else is public fund data).

| Who | Command | What it does |
|---|---|---|
| The Mac that fetches the data, once a month after the new disclosures load | `nps data publish` | Uploads a fresh copy (about 13 MB), replacing the old one. Needs the SSH push set up on that Mac |
| Any other computer or codespace | `nps data pull` | Downloads the newest copy. Codespaces do this automatically |

`nps data pull` refuses to replace a database it didn't download itself, so running it on the Mac by
mistake can't overwrite the original.

**Refreshing on GitHub instead of the Mac (trial).** On the repo page: **Actions** → **Refresh data** →
**Run workflow**. Leave "publish" unticked the first time: it reports which fund websites answer GitHub's
servers (summary on the run's page; full reports under *Artifacts*). Tick "publish" once that looks right.
Fund houses that block automated downloads still need their files saved by hand (section 5b).

**Other ways:**

The code alone starts with an empty database. Two options:

| Option | How | Time |
|---|---|---|
| **Copy a checkpoint** (recommended) | On the old computer: `nps checkpoint` → copy the `.tar.gz` it makes (in `~/NPS Checkpoints`) to the new one → unpack it and follow `RESTORE.txt` inside | Minutes |
| Fetch everything again | `nps run backfill` (or with Docker: `docker compose run --rm app nps run backfill`) | An hour or more; the scrapers are deliberately slow and polite |

A checkpoint is one file holding **all the code with its full history plus a database snapshot**. Make one now and then
(say, monthly) and keep it somewhere safe (cloud drive, USB stick). Add `--with-raw` to include every downloaded source file too.

Restore a checkpoint:

```bash
tar -xzf nps-checkpoint-YYYYMMDD-HHMM.tar.gz
cd nps-checkpoint-YYYYMMDD-HHMM
git clone nps-code.bundle nps-tracker
mkdir -p nps-tracker/data && cp nps.db nps-tracker/data/
cd nps-tracker            # now run it with section 1 (B or C)
```

---

## 3. Get the code

- From GitHub (once pushed): `git clone <your repository URL>`
- From a checkpoint: see section 2.

---

## 4. Everyday commands

| Command | What it does |
|---|---|
| `nps serve` | Start the app in your browser |
| `nps run daily` | Fetch new NAVs and portfolios and recompute everything. Safe to run any number of times |
| `nps status` | When data was last updated; anything that needs attention |
| `nps doctor` | Check that every source website is reachable |
| `nps ingest` | Load files you saved into the inbox folder (see 5b) |
| `nps checkpoint` | Make a portable backup (section 2) |
| `nps data publish` | Share a cleaned copy of the database on GitHub, for codespaces and other computers (section 2) |
| `nps data pull` | Download the newest shared copy (codespaces do this by themselves) |
| `nps content make …` | Video content from a transcript, without the app (section 6) |
| `nps annotate publish` | Send your live-annotator sessions, card edits, brand kit and chosen style to GitHub for the morning post drafts (section 7) |
| `nps sources` | Regenerate SOURCES.md |
| `nps verify --month 2026-10` | Build a verification report you can check against the source files |

With Docker, put `docker compose run --rm app` in front of any of these, e.g. `docker compose run --rm app nps status`.

---

## 5. Adding fund data

### 5a. Follow more mutual funds (no code)

Open `sources/mf_universe.yaml`:

- **`categories`** — which kinds of funds (Focused, Large & Mid, Flexi, Mid, Small, Innovation, Multi Asset).
- **`amcs`** — which fund houses, written exactly as AMFI names them (e.g. `Mirae Asset Mutual Fund`).

Save, then run `nps run daily`. Funds, AMFI codes and NAVs are looked up automatically.
If the fund house is one we already read (see SOURCES.md), its portfolios load too. If it is new, it appears in the app
as "no data yet" until a reader (an "adapter") is written for its website — see 5c.

### 5b. Files you download yourself (the inbox)

Some websites ask automated tools not to download their files (Axis, Kotak, Canara Robeco, ICICI Prudential, Bandhan,
Bajaj Finserv, Trust, and several NPS pension funds). For those:

1. Open the fund house's page (the app's fund picker shows a **Download page ↗** link; also in SOURCES.md).
2. Download the monthly portfolio file (Excel).
3. Save it, under any name, into the **`NPS Inbox`** folder in your home folder (with Docker: the `inbox/` folder next to the code).

On the original Mac a watcher loads it within seconds. Elsewhere, run `nps ingest` (or `nps run daily`).
Files that load move to `NPS Inbox/processed`; anything that can't be read moves to `NPS Inbox/needs-attention`
with a note explaining why.

### 5c. A new website (needs a developer or an AI coding agent)

Each fund house's reader is a few lines in `nps/sources/mf.py` (mutual funds) or `nps/sources/pf_*.py` (NPS):
where the page is, how to recognise the monthly file links, and whether a file holds one fund or all of them.
Give an AI coding agent this README, `CLAUDE.md` and `sources/mf_amcs.yaml` and ask it to "add an adapter for
<fund house>, test it on a real file, and update SOURCES.md". Every reader is checked by the same rules before
any number is loaded (holdings must add up to the fund's assets), so a wrong reader quarantines files rather than
showing wrong numbers.

---

## 6. Video content: the Content studio

Turns a review video's transcript into YouTube chapters, titles and description, Shorts / Reels clips (English and
Hinglish hooks), an X thread, an Instagram carousel, Threads and LinkedIn posts, on-screen cards and a compliance check.
Numbers come from your fund data, never from the speech.

1. `nps serve`, then click **Content studio** in the top menu (or open http://127.0.0.1:8000/content).
2. **New video** → paste the transcript (YouTube: *…more* → *Show transcript*, select all, copy) or upload an
   `.srt` / `.vtt` file. To try it first, click **Try the October example**.
3. Pick the fund category and the data month, give it a title, add the YouTube link, click **Make content**.
4. **Claude step:** click *Copy prompt*, paste it into a new chat at claude.ai, copy Claude's reply, paste it back,
   click *Build outputs*. (With a Claude API key on this computer this step happens by itself.)
5. Every output has a **Copy** button and a character count against the platform's limit. Read the **Checks** and
   **Compliance** tabs before posting.

If captions get a name wrong (e.g. "Canada" for Canara), add a line in **Word list** and click Make content again.
Results are kept in `reports/content/` on this computer. The same thing works from the terminal:
`nps content make transcript.txt --month 2026-10 --category Small` and `nps content render <folder>`.

---

## 7. Live annotator: highlight what you're talking about on RupeeVest / NSE

While you record and talk over a RupeeVest or NSE page, a small panel in the browser listens to what you say.
When you name a fund or a stock, it **highlights that name on the page** and shows a **card with the exact numbers**
from your own database (% of the fund before → now, ₹ crore bought or sold, change in units, status). Everything you
say is kept as a **session log**; every morning a Claude routine turns new sessions into **draft posts** (Instagram
carousel with your own branded images, Threads post, YouTube chapters) and puts each in a **GitHub issue** for you to
review. Nothing is ever posted for you.

**For now you type (or paste) what you said**: real speech recognition plugs in later (see "Speech" below).

### Try it in 3 steps

1. **Install the browser script (once).** Install the **Tampermonkey** extension (Chrome, Edge, Firefox or Safari:
   https://www.tampermonkey.net). Open `annotator/nps-annotator.user.js` from this repository on GitHub, click **Raw**,
   and Tampermonkey offers to install it: click **Install**. (Or: Tampermonkey icon → *Create a new script* → paste the
   whole file → *File → Save*.) In Chrome, also turn on **Allow user scripts** for Tampermonkey if Chrome asks
   (Extensions → Tampermonkey → Details).
2. **Start the app:** `nps serve` (it must keep running while you record).
3. **Open any RupeeVest page** (for example a multi-asset fund's portfolio page). A dark panel appears bottom-left.
   Pick **Data month** and **Category**, then:
   - **Demo first:** choose *Speech source → Demo: October sample video*, speed 30×, click **Start session**. It replays
     the October multi-asset video's captions; names that are on the page light up and cards appear bottom-right.
     Click **Stop & save** when it says "Demo finished".
   - **For real:** choose *Type / paste what you said*, click **Start session** when you start recording, type or
     paste each sentence and press Enter. Click **Stop & save** at the end.

The app must run **on the same computer as the browser** (the Mac or Docker on it). A codespace won't work for this:
the browser script can only reach your own computer.

The first time Tampermonkey asks whether the script may connect to `127.0.0.1` (your own computer): choose
**Always allow**. If the panel says *Not connected*, `nps serve` isn't running.

What the script does **not** do: it never clicks, scrolls to other pages, fills in or submits anything, and never sends
anything to RupeeVest or NSE. It only marks names in the text you are looking at, and talks only to your own computer.

### Where sessions go

Each session is saved as one file in `content/sessions/` (named by date, time and title, e.g.
`2026-11-30-1015-multi-asset-october.json`). To get them to GitHub so the morning routine sees them:

```bash
nps annotate publish
```

(This commits the new session files and pushes them. The same by hand: `git add content/sessions`, `git commit -m "Sessions"`,
`git push`.) `nps annotate sessions` lists them and shows which already have posts.

### Every morning at 9: post drafts as GitHub issues

A Claude routine runs daily around 9:00 India time, even when your Mac is off. For each new session it makes the card
images, writes the Instagram caption, the Threads post and YouTube chapters, checks every number against the database,
and opens **one GitHub issue per session** titled "Posts: <session title>", with the images shown inside the issue and any
statements flagged that could read as advice. The exact instructions are in `content/routines/morning-posts.md`.

You can make the same drafts yourself on the Mac:

```bash
nps annotate posts content/sessions/<session file>.json
```

It writes `content/posts/<session>/` with the images and `prompt_for_claude.md`. Paste the prompt into Claude, save the
reply as `posts.md` in that folder, then run `nps annotate check content/posts/<session>` to list any number that is not
from your data.

### Choose the look of the post images (12 styles)

Open **Content studio → Post styles** (http://127.0.0.1:8000/content/styles). Twelve designs, all showing the same
numbers: Midnight, Newsprint, Pencil sketch, Marker board, Watercolour, Pop colour, Glass gradient, Risograph, Neon night,
Sparkle, Festive and Confetti. For any session you can:

- **Preview** every card in a style (← → keys move between cards) and see the same card in all other styles side by side;
- **Download** one card, or all cards as a **.zip**, as **JPG** (smaller) or **PNG** (sharpest), 1080 × 1350 each;
- click **Use for drafts** to make it the style the 9am routine uses (saved in `content/post_style.yaml`: commit and push
  it, e.g. `git add content/post_style.yaml && git commit -m "Post style" && git push`).

**Edit the cards** (✎ *Edit cards* on the same page, or *Edit this card* in the preview):

- the words on the first card (title, subtitle, the "Swipe" line) and on the closing card;
- which cards are in the post and their order (↑ ↓ to move, ✕ to remove, *+ Add* for names left out);
- a tidier name on a card ("Jio Platforms" instead of "JIO PLATFORMS LIMITED"): it must share a word with the
  disclosed name, so the numbers always stay with the right company;
- for a stock: which fund's numbers are the headline, and which other funds are listed (up to 3).

The preview on the right redraws as you type. **Numbers can't be edited** (🔒): % of the fund, ₹ bought / sold, change
in units, status and assets always come from the disclosures, and a number typed into a title must already be one of
the card numbers. Edits are saved per session in `content/edits/`.

**Brand kit** (top of the page): channel name, your @handle (shown on every card and as "Follow @…" at the end), an
accent colour (used in every style, lightened or darkened a little where needed so text stays readable) and a logo
(PNG with a transparent background works best). Saved in `content/brand.yaml` and `content/brand/logo.png`.

**Sizes:** *Feed 4:5* (1080 × 1350, Instagram and Threads posts), *Square 1:1* (1080 × 1080, a compact layout with
fewer rows) and *Story 9:16* (1080 × 1920: the same card with space above and below for Instagram's own buttons).

`nps annotate publish` sends sessions, edits, brand kit and chosen style to GitHub together, so the morning drafts
match what you see.

From a terminal: `nps annotate styles` lists them, `nps annotate styles --use neon --size story` sets the default, and
`nps annotate posts <session> --style festive --size square --format jpg` makes one session in one style and size. Examples of every style:
[docs/post-styles](docs/post-styles/README.md).

The channel name, handle, accent colour and logo come from the brand kit (above). The disclaimer on the last image is the one in
`content/glossary.yaml`.

### Speech (later)

Speech recognition is a placeholder for now. A real recogniser (for example Whisper or Vosk, running on your own computer)
plugs in as one more "speech source" in the browser script: the comment at the end of `annotator/nps-annotator.user.js`
says exactly where. Matching, highlighting, cards and session logs stay the same.

---

## 8. Fund scorecard and on-screen scores

Scores each fund 0-100 every month against its category, and shows the scores on screen while you record.

| Score | What it asks | Weight |
|---|---|---|
| Returns | What share of the category did it beat? | 20% |
| Right calls | Were last month's buys and sells right, judged by this month's prices? | 25% |
| Chart timing | Did it chase, catch a falling knife or sell late? | 10% |
| Asset calls | Did its cash, gold / silver, REIT, foreign, bond and hedge positions pay off? | 10% |
| Sector picks | Did it own more of the sectors that rose? | 10% |
| Defence | How little did it fall on the category's down days (3 months)? | 15% |
| Sideways | What did it make on flat days (3 months)? | 10% |

Multi-asset funds use different weights. Weights, limits, the words on the stamp, the disclaimer and your list of review
funds are all in `content/scorecard.yaml`. A score that can't be worked out shows "–" and says why; it is never guessed.

**Set up once**

1. OBS: **Sources → + → Browser**, address `http://127.0.0.1:8000/overlay`, size = your OBS canvas (2560×1440 on the Mac).
2. Tampermonkey: add `userscripts/mmr-score-remote.user.js`. Allow it to connect to `127.0.0.1` when asked.

**While recording** (`nps serve` must be running), on a RupeeVest page opened with your `?group=` links:

| Keys | Shows |
|---|---|
| Option + S | Score card of the fund on this page |
| Option + N | Next: the card, then its right / wrong calls one by one |
| Option + B | Ranking of the category |
| Option + C | Who caught it: the best sector and stocks, and which funds owned them |
| Option + H | Hide |

The **Fund scorecard** page has the same buttons, and every score in its table can be clicked to put it on screen.

---

## 9. If you need to work on it without Claude

| | |
|---|---|
| Languages | Python 3.12 (data, API) · TypeScript / Next.js (web pages) |
| Run the tests | `uv run pytest` (Python) · `cd web && npm run e2e` (browser tests) |
| Database | One SQLite file: `data/nps.db`. Schema changes go through `db/migrations` (Alembic) |
| Layout | `nps/sources` fetch · `nps/parsers` read files · `nps/normalise` checks · `nps/compute` numbers · `nps/api` server · `nps/content` video content · `web/` pages |
| Rules every number follows | `docs/requirements_v0.1.md`, `DECISIONS.md` |

---

## 10. Keeping a copy on GitHub

The code is at **https://github.com/ai-for-decision/NPS-Tracker** (public). This Mac signs in with an SSH key, so
sending new work is just:

```bash
git push
```

The `data/` folder (database and downloaded files) and `reports/` are deliberately **not** pushed; use
`nps checkpoint` for those.
