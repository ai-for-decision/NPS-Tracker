# NPS & Mutual Fund Portfolio Tracker

Tracks NPS pension funds and mutual funds: daily NAVs and returns, monthly holdings, what managers bought and sold,
which companies each fund owns, overlap between funds, sectors, and your own look-through portfolio.
Everything runs on your own computer from public data; nothing is sent anywhere.

- Every website the data comes from: **[SOURCES.md](SOURCES.md)**
- Why things work the way they do: [DECISIONS.md](DECISIONS.md) · what was built when: [PROGRESS.md](PROGRESS.md)
- Build rules for an AI coding agent: [CLAUDE.md](CLAUDE.md)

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

## 7. If you need to work on it without Claude

| | |
|---|---|
| Languages | Python 3.12 (data, API) · TypeScript / Next.js (web pages) |
| Run the tests | `uv run pytest` (Python) · `cd web && npm run e2e` (browser tests) |
| Database | One SQLite file: `data/nps.db`. Schema changes go through `db/migrations` (Alembic) |
| Layout | `nps/sources` fetch · `nps/parsers` read files · `nps/normalise` checks · `nps/compute` numbers · `nps/api` server · `nps/content` video content · `web/` pages |
| Rules every number follows | `docs/requirements_v0.1.md`, `DECISIONS.md` |

---

## 8. Keeping a copy on GitHub

The code is at **https://github.com/ai-for-decision/NPS-Tracker** (public). This Mac signs in with an SSH key, so
sending new work is just:

```bash
git push
```

The `data/` folder (database and downloaded files) and `reports/` are deliberately **not** pushed; use
`nps checkpoint` for those.
