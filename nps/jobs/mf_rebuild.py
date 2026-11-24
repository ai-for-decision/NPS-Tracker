"""Rebuild mutual-fund holdings from files already in the raw store (after a mapping / gate rule changes).

Deletes only derived MF rows (holding, scheme_month, portfolio_file for scheme keys 'MF...'); raw files, NAVs and
the NPS pension-fund data are untouched. The next `nps run mf` re-reads every file through the current rules.
"""

from __future__ import annotations

import sqlalchemy as sa

from nps.db import DB


def clear(db: DB) -> dict:
    t = db.t
    with db.engine.begin() as c:
        files = sa.select(t.portfolio_file.c.raw_file_id).where(t.portfolio_file.c.scheme_key.like("MF%"))
        q = c.execute(t.quarantine.update().where(t.quarantine.c.raw_file_id.in_(files), t.quarantine.c.resolved_at.is_(None))
                      .values(resolved_at=sa.func.current_timestamp())).rowcount
        h = c.execute(t.holding.delete().where(t.holding.c.scheme_key.like("MF%"))).rowcount
        m = c.execute(t.scheme_month.delete().where(t.scheme_month.c.scheme_key.like("MF%"))).rowcount
        f = c.execute(t.portfolio_file.delete().where(t.portfolio_file.c.scheme_key.like("MF%"))).rowcount
        a = c.execute(t.instrument_alias.delete().where(t.instrument_alias.c.source.like("mf\\_%", escape="\\"),
                                                        t.instrument_alias.c.raw_isin == "")).rowcount
    return {"holdings_deleted": h, "months_deleted": m, "files_reset": f, "quarantine_resolved": q, "label_aliases_reset": a}
