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
- **Why:** CLAUDE.md rule 7.
- **Open:** how to get HDFC, Kotak and NSE data; see the M0 gate report.
