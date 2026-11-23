# NPS Portfolio Tracker

Local tracker for NPS schemes: NAV and returns, monthly holdings, month-on-month changes.
See `CLAUDE.md` for the build guide.

## Commands

```
nps doctor            # check tools, database and every source website
nps doctor --offline  # skip the internet checks
```

More commands (`run`, `verify`, `serve`, `status`, `schedule`) arrive in later milestones.

Reports are written to `reports/`; data lives in `data/` (both stay on this laptop, not in git).

## Setup (already done on this laptop)

- `uv` and Python 3.12 via uv, Node 22 in `~/.local/opt/node`, all in user space.
- `uv tool install --editable .` puts `nps` in `~/.local/bin`.
- Developers: `uv sync` then `uv run pytest`.
