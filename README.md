# Data snapshot (do not edit)

This branch holds only the latest cleaned copy of the tracker's database. It is replaced on every
refresh, so it has no history. The code is on `main`.

- `nps.db.gz`: SQLite database, gzip-compressed. Personal tables are emptied.
- `manifest.json`: checksum, size, months included and when it was exported.

Get it into a checkout with `nps data pull` (Codespaces does this automatically).
