# Hosting the NPS Tracker for everyone (free)

Decided 13–14 Dec 2026: public site, anyone can sign in with Google, **no purchases**.

| Piece | Free choice | Why |
|---|---|---|
| Server | Oracle Cloud "Always Free", Arm VM in **India (Mumbai or Hyderabad)** | Runs the same Docker container as your Mac. An Indian address may reach the sources GitHub couldn't (ICICI PF, HSBC, Sundaram, Union). |
| Web address | `yourname.duckdns.org` from DuckDNS | Free. duckdns.org is on the Public Suffix List, so your name counts as its own site. |
| HTTPS | Caddy + Let's Encrypt | Free, automatic renewal. |
| Sign-in | "Sign in with Google" in the app | Free. Asks only for name, email, picture. |
| Nightly update | cron on the server (`nps run daily` at 22:00 IST) | GitHub Actions stays a free fallback. |
| Backups | `nps backup` nightly, 14 days kept | Both databases, consistent copies while the site runs. |

## Exactly what you need to do (about 45 minutes, all free)

You create the three accounts yourself: they're yours, and only you should hold their passwords.

### 1. Oracle Cloud (the server)
1. Sign up at oracle.com/cloud/free.
2. **Home region: India West (Mumbai) or India South (Hyderabad).** This can't be changed later, and free servers only run in the home region.
3. Oracle asks for a card to confirm who you are. Nothing is charged within the free limits; you may see a small temporary hold that's released.
4. Customer type **Individual** (same free allowance; Company only adds paperwork).
5. The server (Ubuntu 24.04, Arm "A1.Flex", 2 cores / 12 GB, or 1 core / 6 GB) is made by `deploy/oracle-free-server.sh`, because Oracle's free Arm servers in India are often **"Out of capacity"** and pressing Create by hand rarely works:
   - `uv tool install oci-cli`, an API key in `~/.oci/` (its public half added under Oracle → My profile → Tokens and keys → API keys).
   - `deploy/oracle-free-server.sh network` once: network with only ports 22 (key login), 80, 443 open.
   - `caffeinate -i deploy/oracle-free-server.sh launch`: asks once every 90 s (Oracle answers "slow down" to more), alternating 2 cores/12 GB and 1 core/6 GB, until a server is made; then a Mac notification. Log: `reports/oracle_retry.log`. Oracle IDs are kept in `~/.oci/nps-server.env`, not in the repository.

### 2. DuckDNS (the web address)
1. Go to duckdns.org and sign in (with Google or GitHub).
2. Pick a name, e.g. `mmr-nps`. Your address becomes `https://mmr-nps.duckdns.org`.
3. Once the Oracle server exists, put its public IP address in the "current ip" box and press update.
4. DuckDNS shows a **token**. Treat it like a password: don't paste it into chats.

### 3. Google Cloud (the sign-in button)
1. console.cloud.google.com → create a project, e.g. "NPS Tracker". No billing account is needed.
2. **Google Auth Platform / OAuth consent screen**: External; app name; your support email; scopes `openid`, `email`, `profile` only; then **Publish app** (moves it out of "Testing", which limits sign-ins to 100 listed testers). With only these basic scopes Google doesn't require its long app review.
3. **Credentials → Create OAuth client ID → Web application.**
   Authorised redirect URI: `https://mmr-nps.duckdns.org/auth/callback` (your DuckDNS name).
4. Google shows a **Client ID** and **Client secret**. The secret is a password too.

### 4. What goes on the server
From the Mac: `deploy/push-to-server.sh --data` (committed code plus, the first time, a consistent copy of the market data). On the server: `bash ~/NPS-Tracker/deploy/server-setup.sh` (time zone, swap, Docker, and opens ports 80/443 in the server's own firewall, which Oracle's Ubuntu images close), then `bash ~/NPS-Tracker/deploy/set-secrets.sh`, which writes `deploy/.env`:

| Setting | Where it comes from |
|---|---|
| `NPS_DOMAIN`, `NPS_PUBLIC_URL` | your DuckDNS name |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | step 3 |
| `NPS_SECRET_KEY` | made for you by `set-secrets.sh` |
| `NPS_ADMIN_EMAILS` | your Google email (always admin) |

`set-secrets.sh` asks for the Google client secret without showing it; secrets never go into the repository (`deploy/.env` is git-ignored) or into a chat.

### 5. Start it
```
docker compose -f deploy/docker-compose.hosted.yml up -d --build
crontab deploy/cron.example   # nightly update 22:00, backup 23:30
```
Then, before moving the nightly job off your Mac: run `nps doctor` on the server and compare with the Mac (as we did for GitHub on 13 Dec).

## How it works (for the record)

- **Two databases.** `data/nps.db` = market data (schemes, holdings, NAVs), refreshed by jobs and safe to replace. `data/users.db` = accounts, sessions, saved portfolios / screens / watchlists, admin history. A data refresh can never touch anyone's saved work. Saved work refers to market data only by stable keys (scheme key, instrument id, coin symbol).
- **Roles.** Visitor (browse, X-ray without saving) · member (saves own work) · editor (closes held-back files with a reason, uploads files from fund houses that forbid automatic downloads) · admin (people, roles, change history with undo). The video tools (Content studio, annotator, OBS overlay) answer only to admins on the hosted site.
- **Security.** Google sign-in with PKCE, state and nonce; session cookie HttpOnly + Secure + SameSite=Lax; only a SHA-256 of it is stored; writes from other websites refused (Origin check); sign-in never redirects off-site.
- **Speed.** Market answers are cached in memory until the data changes (ETag → "304 Not Modified" on repeat visits), gzip-compressed once, warmed at start-up. Measured on the real data (14 Dec): repeat calls ~1 ms instead of 5–120 ms; screener 708 KB → 70 KB; a new company search 1 ms instead of 48 ms. App files are cached by browsers for a year (their names change when they change).
- **Asset classes** live in one registry (`nps/assets.py`): NPS schemes, mutual funds and shares held directly are looked through today; crypto, gold and deposits can be saved but are listed as "not included yet" in the X-ray, never estimated.

## Adding crypto later (what it needs)
1. A price source we may use: a public market-data API with terms that allow it, called politely (CLAUDE.md rule 7).
2. A `crypto_price` table (market database, one Alembic migration) and a daily job.
3. Switch `crypto` in `nps/assets.py` from "planned" to "direct" with a provider that values a holding. Saved portfolios already store crypto lines, so nothing saved needs changing.

## Not tested yet
- A real Oracle server, DuckDNS, Caddy and real Google sign-in (tested here with a simulated Google answer and a simulated admin session).
- Which data sources answer an Oracle India address.
- The Docker image on Arm.
