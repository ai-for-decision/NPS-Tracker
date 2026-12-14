# Inbox: files from fund houses that block automatic downloads

Upload a fund house's monthly portfolio file here (on GitHub: this folder → **Add file → Upload files** → Commit).
The nightly update (22:00 IST, or Actions → "Refresh data" → Run workflow) loads it with the same parsers and checks
as every other file, then removes it from here. A file that fails a check is moved to `needs-attention/` with a
`.txt` note saying why; nothing is ever loaded without passing the checks.

Accepted: spreadsheets (.xlsx, .xls, .xlsm, .xlsb) exactly as the fund house published them (don't edit them).
