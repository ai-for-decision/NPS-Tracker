# NPS Portfolio Tracker

Local tracker for NPS schemes: NAV and returns, monthly holdings, month-on-month changes.
See `CLAUDE.md` for the build guide.

## Commands

```
nps doctor            # check tools, database and every source website
nps doctor --offline  # skip the internet checks
```

```
nps run daily                 # NAV, inception/MSF (weekly), PF + MF portfolios (days 1-20, then weekly), recompute
nps run backfill [--from YYYY-MM]
nps run portfolios [--months 7]   # LIC, Aditya Birla, ICICI, DSP, Axis E Tier I
nps run mf [--months 6]           # small-cap mutual-fund demo (5 funds)
nps verify                    # returns vs NPS Trust (M1 gate)
nps verify --month 2026-10    # holdings verification report (M3 gate)
nps serve                     # app at http://127.0.0.1:8000 (screener, tracker, biggest moves, overlap & metrics)
nps status
```

`nps schedule` arrives in M4.

Reports are written to `reports/`; data lives in `data/` (both stay on this laptop, not in git).

## Setup (already done on this laptop)

- `uv` and Python 3.12 via uv, Node 22 in `~/.local/opt/node`, all in user space.
- `uv tool install --editable .` puts `nps` in `~/.local/bin`.
- Developers: `uv sync` then `uv run pytest`; browser tests: `cd web && npm run e2e` (starts its own server on :8123).
