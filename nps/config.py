"""Paths, database URL and scraper politeness settings. One place for all of them."""

from __future__ import annotations

import os
from pathlib import Path

from nps import __version__

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("NPS_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
QUARANTINE_DIR = DATA_DIR / "quarantine"
REPORTS_DIR = Path(os.environ.get("NPS_REPORTS_DIR", ROOT / "reports"))
RUNS_LOG = REPORTS_DIR / "runs.log"
MIGRATIONS_DIR = ROOT / "db" / "migrations"

DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DATA_DIR / 'nps.db'}")
# Users' own data (accounts, sessions, saved portfolios, screens, watchlists, admin history) lives in a SEPARATE
# database: market data can then be refreshed or replaced wholesale without ever touching anyone's saved work.
USER_DATABASE_URL = os.environ.get("USER_DATABASE_URL", f"sqlite:///{DATA_DIR / 'users.db'}")
USER_MIGRATIONS_DIR = ROOT / "db" / "user_migrations"

# Politeness (CLAUDE.md rule 7): at most 1 request every 2 s per host.
MIN_SECONDS_PER_HOST = 2.0
REQUEST_TIMEOUT_S = 30.0
MAX_RETRIES = 3
BACKOFF_BASE_S = 2.0
USER_AGENT = (
    f"nps-tracker/{__version__} (personal, non-commercial NPS portfolio research; "
    "polite: <=1 req/2s per host, honours robots.txt)"
)

# Inbox: portfolio files saved here by hand (for sites that block automated access) are picked up automatically.
INBOX_DIR = Path(os.environ.get("NPS_INBOX", Path.home() / "NPS Inbox"))

# Video channel: shown on the branded post cards (nps annotate posts). Change it here when the name is final.
CHANNEL_NAME = "Actionable Insights for Financial Intelligence"

# Live annotator: session logs and the post drafts made from them (both committed to the repo).
SESSIONS_DIR = ROOT / "content" / "sessions"
POSTS_DIR = ROOT / "content" / "posts"
