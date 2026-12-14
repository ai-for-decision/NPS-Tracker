# Hosting the NPS Tracker for everyone (free, no server)

Decided 14 Dec 2026: public site, anyone can sign in with Google, **no purchases, no server to look after**.

| Piece | Free choice | Why |
|---|---|---|
| Website + market data | **GitHub Pages** at `https://ai-for-decision.github.io/NPS-Tracker/` | Ready-made files, served worldwide. Nothing can run out of capacity, crash or be switched off for being idle. ~100 GB of downloads a month allowed. |
| Sign-in + saved work | **Firebase** (Google), free "Spark" plan | Google sign-in built in; a database for portfolios, screens, roles and the admin history. No card needed, so it can never charge you. |
| Nightly update | **GitHub Actions** ("Refresh data", 22:00 IST), then "Publish website" rebuilds the site | Nothing depends on a computer being on. Downloaded files are kept in the project's Releases (`raw-YYYY-MM`), never in the code, so the repository stays small. |

An Oracle Cloud server was tried first (14 Dec): its free Arm servers in India were "out of capacity", and free-only accounts can have idle servers stopped. The server version of the app (sign-in, users database, roles, admin) still exists and works on the Mac; it's ready if a server is ever wanted (`deploy/oracle-free-server.sh` and friends).

## How it works

- `nps site build --to site-data` writes **every answer the website asks for** as files (~10,000 files, ~210 MB for 10 months of holdings), using the app's own code, so every number has one definition (CLAUDE.md rule 9). See `nps/site.py`.
- In the browser, `web/lib/hosted/` answers the pages' `/api/...` requests from those files, so the pages are unchanged. Where a page allows endless combinations (filters, fund baskets, shorter windows), it slices or filters the widest saved answer; the X-ray and "compare two funds" are computed in the browser in exact decimals.
- **Checked against the real API**: `uv run python scripts/check_site.py --site site-data` asks both the same few thousand questions (every page, filters, baskets, windows, random X-ray portfolios). 14 Dec: 2,081 requests, **0 differences**. The nightly GitHub job runs this check and **refuses to publish** if anything differs.
- Firebase rules (`deploy/firebase/firestore.rules`) decide who can read or change what; the web page can't override them. Everyone starts as a member; admins are the Google emails listed in the Firestore document `config/admins` (set in the Firebase console, never in this public repository). Admins can change roles, switch accounts off and undo, with a change history.
- Online, the Mac-only tools are hidden: Content studio, held-back files, uploads and data-run status stay in the app on the Mac.
- Preview the hosted build on the Mac: `NEXT_PUBLIC_BASE_PATH=/NPS-Tracker NEXT_PUBLIC_HOSTED=1 npm run build --prefix web`, `uv run nps site build --to site-data`, then `uv run python scripts/serve_site.py` and open http://localhost:8130/NPS-Tracker/.

## One-time setup (about 20 minutes)

### 1. Firebase (sign-in and saving)
1. console.firebase.google.com → **Add project** → choose the existing Google Cloud project you made for sign-in. Google Analytics: off.
2. **Authentication** → Get started → Sign-in method → **Google** → Enable → Save. Then Settings → Authorised domains → add `ai-for-decision.github.io`.
3. **Firestore Database** → Create database → location **asia-south1 (Mumbai)** → production mode. Then the **Rules** tab → paste `deploy/firebase/firestore.rules` → Publish.
4. Firestore → Data → Start collection `config` → document id `admins` → field `emails`, type array, your Google email(s).
5. Project settings → Your apps → **Web** (`</>`) → register "NPS Tracker web" (no Firebase Hosting) → copy the `firebaseConfig` values (as JSON) into the repository variable `FIREBASE_WEB_CONFIG` (Settings → Secrets and variables → Actions → Variables), and for local previews into `deploy/firebase/web-config.json` (git-ignored). These values are public by design (every visitor's browser gets them); the rules are what protect the data. Kept out of the repository only so Google's key scanners don't raise false alarms.

### 2. GitHub Pages
Repository → Settings → Pages → Source: **GitHub Actions**. The workflow `.github/workflows/site.yml` publishes on every change to `main`, every night at 23:30 IST, or by hand (Actions → Publish website → Run workflow).

### 3. Keeping the data fresh (automatic)
- Every night at 22:00 IST GitHub runs "Refresh data": NAVs, new monthly holdings (days 1–20 of a month, weekly after), and files uploaded to `inbox/`. If it didn't crash it publishes the database (`data` branch), keeps the newly downloaded files as a zip in Releases, clears loaded files from `inbox/`, and "Publish website" rebuilds the site. A failed update never replaces the data.
- Website → Admin → **Data updates**: "Update data now", "Upload a fund house's file" (into `inbox/`), "Rebuild the website" (each opens the GitHub page that does it), the last updates, fund houses still waiting for a file, held-back files.
- Sources that don't answer GitHub's servers (13 Dec trial): ICICI Pension Fund (403), HSBC and Sundaram (timeouts), Union (refused). Upload their monthly files through the Admin page. LIC works since 15 Dec: its site sends the wrong intermediate certificate, so `nps/certs/intermediates.pem` adds the right public one (verification is never switched off).
- The Mac is optional: `nps data pull` gives it the latest data; `nps run daily --publish` still works if ever wanted.

## Limits to watch
- GitHub Pages: 1 GB per site. Today ~210 MB; each new month adds ~20 MB. The nightly job warns at 700 MB and stops at 900 MB; the fix is to keep the last 24 months online (older months stay in the Mac app).
- Firebase free plan: 1 GB stored, 50,000 reads and 20,000 writes a day. Saved portfolios are tiny; a visit by a signed-in person costs a handful of reads.

## Adding crypto later (what it needs)
1. A price source we may use: a public market-data API with terms that allow it, called politely (CLAUDE.md rule 7).
2. A `crypto_price` table (market database, one Alembic migration) and a daily job.
3. Switch `crypto` in `nps/assets.py` from "planned" to "direct". Saved portfolios already store crypto lines.

## Not tested yet
- Real Google sign-in through Firebase and the Firestore rules (needs the Firebase project from step 1).
- The GitHub Pages workflow itself (needs step 2 and the code on `main`).
