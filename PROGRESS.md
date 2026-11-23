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
