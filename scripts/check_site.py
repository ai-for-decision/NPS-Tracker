"""Check the hosted site against the real API: same requests, same answers, to the last digit.

    uv run python scripts/check_site.py --site site-data            # after `nps site build --to site-data`
    uv run python scripts/check_site.py --site site-data --n 400     # more random cases

Builds a few thousand requests (every page, filters, baskets, windows, random X-ray portfolios), asks the API
in-process (as `nps serve` would answer) and the hosted browser layer (web/lib/hosted, run in Node on the built
files), and lists every difference. Exit code 1 if any.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cases(db: Path, n: int, seed: int) -> list[dict]:
    rnd = random.Random(seed)
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    sm = c.execute("select scheme_key, month from scheme_month order by scheme_key, month").fetchall()
    schemes = sorted({k for k, _ in sm})
    months = sorted({m for _, m in sm})
    nps_s = [k for k in schemes if not k.startswith("MF")]
    mf_s = [k for k in schemes if k.startswith("MF")]
    insts = [i for (i,) in c.execute("select distinct instrument_id from mart_holding_change")]
    names = [x for (x,) in c.execute("select name from instrument where name is not null")]
    q = lambda **p: "&".join(f"{k}={v}" for k, v in p.items())
    from urllib.parse import quote

    out = [{"url": u} for u in ["/api/meta", "/api/screener", "/api/assets", "/api/holdings/schemes", "/api/mf/pending",
                                "/api/scores/options", "/api/scores"]]
    for (cat,) in c.execute("select 1 limit 0"):
        pass
    for k in schemes:  # tracker: every scheme, default and every window at its latest month
        out.append({"url": f"/api/tracker?scheme={quote(k)}"})
        for w in (2, 3, 4, 6, 12, 24):
            out.append({"url": f"/api/tracker?scheme={quote(k)}&months={w}"})
    for k, m in rnd.sample(sm, min(n, len(sm))):  # older months, random windows
        out.append({"url": f"/api/tracker?scheme={quote(k)}&months={rnd.choice([2, 3, 4, 6, 12])}&month={m}"})
    rows = c.execute("select scheme_key, month, instrument_id from mart_holding_change").fetchall()
    for k, m, i in rnd.sample(rows, min(n, len(rows))):
        out.append({"url": f"/api/popup?scheme={quote(k)}&month={m}&instrument={i}"})
    for i in rnd.sample(insts, min(n // 2, len(insts))):
        out.append({"url": f"/api/company/{i}?months={rnd.choice([3, 4, 6, 12])}&universe={rnd.choice(['nps', 'mf'])}"})
    for u in ("nps", "mf", "all"):
        out.append({"url": f"/api/company/search?universe={u}&limit=25"})
        for word in ["infosys", "hdfc bank", "reliance", "ltd", "bank", "INE", ""] + [rnd.choice(names).split()[0] for _ in range(8)]:
            out.append({"url": f"/api/company/search?q={quote(word)}&universe={u}&limit={rnd.choice([12, 20, 25])}"})
    for u, pool in (("nps", nps_s), ("mf", mf_s), ("all", schemes)):
        out.append({"url": f"/api/moves?universe={u}&limit=300"})
        out.append({"url": f"/api/analytics?universe={u}&pairs=false"})
        out.append({"url": f"/api/analytics?universe={u}"})
        for m in months:
            out.append({"url": f"/api/moves?universe={u}&month={m}&limit=300"})
        for _ in range(n // 10):
            pick = ",".join(rnd.sample(pool, rnd.randint(1, min(6, len(pool)))))
            p = {"universe": u, "direction": rnd.choice(["all", "buys", "sells"]), "limit": rnd.choice([50, 300, 1000])}
            if rnd.random() < .6:
                p["schemes"] = quote(pick)
            if rnd.random() < .4:
                p["statuses"] = rnd.choice(["NEW", "EXIT", "ADD,TRIM", "NEW,EXIT,REENTRY"])
            if rnd.random() < .3:
                p["min_flow_cr"] = rnd.choice([1, 5, 25.5])
            if rnd.random() < .3:
                p["month"] = rnd.choice(months)
            out.append({"url": "/api/moves?" + q(**p)})
            basket = quote(",".join(rnd.sample(pool, rnd.randint(2, min(8, len(pool))))))
            out.append({"url": f"/api/analytics?universe=all&schemes={basket}" + (f"&month={rnd.choice(months)}" if rnd.random() < .3 else "")})
    for k, m in rnd.sample(sm, min(n // 4, len(sm))):
        out.append({"url": f"/api/overlap/similar?scheme={quote(k)}" + (f"&month={m}" if rnd.random() < .5 else "")})
    by_month: dict = {}
    for k, m in sm:
        by_month.setdefault(m, []).append(k)
    for _ in range(n // 2):  # two funds side by side, same month
        m = rnd.choice(months)
        a_, b_ = rnd.sample(by_month[m], 2) if len(by_month[m]) > 1 else (by_month[m][0], by_month[m][0])
        out.append({"url": f"/api/overlap?a={quote(a_)}&b={quote(b_)}&month={m}"})
    out.append({"url": f"/api/overlap?a={quote(schemes[0])}&b=MFNOPE&month={months[-1]}"})
    stocks = [i for (i,) in c.execute("select instrument_id from instrument where asset_type='equity' and isin is not null")]
    for _ in range(n // 2):  # X-ray: random mixes, odd amounts, things that can't be looked through
        items = []
        for _ in range(rnd.randint(1, 6)):
            r = rnd.random()
            amt = rnd.choice([rnd.randint(1, 500) * 1000, round(rnd.uniform(1, 2e6), 2), round(rnd.uniform(0.01, 99), 2), 1e7])
            if r < .7:
                items.append({"asset": "nps" if (k := rnd.choice(schemes)) and not k.startswith("MF") else "mf", "key": k, "amount": amt})
            elif r < .82:
                items.append({"asset": "stock", "key": str(rnd.choice(stocks)), "amount": amt})
            elif r < .88:
                items.append({"asset": rnd.choice(["crypto", "gold", "deposit"]), "key": "BTC", "amount": amt})
            elif r < .93:
                items.append({"asset": "mf", "key": "MFNOPE:Not A Fund", "amount": amt})
            elif r < .97:
                items.append({"scheme": rnd.choice(schemes), "amount": str(amt)})  # the older saved shape
            else:
                items.append({"asset": "stock", "key": "999999999", "amount": amt})
        body = {"items": items}
        if rnd.random() < .3:
            body["months"] = rnd.choice([1, 3, 6, 12, 24])
        out.append({"url": "/api/lookthrough", "body": body})
    out.append({"url": "/api/lookthrough", "body": {"items": []}})
    out.append({"url": "/api/lookthrough", "body": {"items": [{"asset": "nps", "key": schemes[0], "amount": -5}]}})
    return out


def expected(db_url: str, cs: list[dict]) -> list[dict]:
    from fastapi.testclient import TestClient

    from nps.api.app import create_app
    from nps.auth import AuthSettings
    from nps.db import DB, UserDB

    db = DB(db_url)
    udb = UserDB(f"sqlite:///{tempfile.mkdtemp()}/users.db")
    out = []
    with TestClient(create_app(db_factory=lambda: db, user_db_factory=lambda: udb, auth=AuthSettings(mode="local"))) as cl:
        for x in cs:
            r = cl.post(x["url"], json=x["body"]) if "body" in x else cl.get(x["url"])
            body = r.json()
            if x["url"].startswith("/api/popup") and isinstance(body, dict):
                for s in ("source", "prev_source"):
                    if body.get(s):
                        body[s].pop("local_file", None)
            if x["url"] == "/api/mf/pending":
                body.pop("inbox", None)
            out.append({"status": r.status_code, "body": body})
    return out


def diff(a, b, path="") -> str | None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return f"{path}.{k}: only in {'api' if k in a else 'site'}"
            d = diff(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return f"{path}: {len(a)} items vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = diff(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return None if float(a) == float(b) else f"{path}: api {a!r} vs site {b!r}"
    return None if a == b else f"{path}: api {a!r} vs site {b!r}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site-data")
    ap.add_argument("--db", default=str(ROOT / "data" / "nps.db"))
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    cs = cases(Path(a.db), a.n, a.seed)
    exp = expected(f"sqlite:///{a.db}", cs)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(cs, f)
    run = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(ROOT / "web/lib/hosted/check.ts"), a.site, f.name],
                         capture_output=True, text=True)
    if run.returncode:
        print(run.stderr[-3000:])
        return 2
    got = json.loads(run.stdout)
    bad = 0
    kinds: dict[str, int] = {}
    for x, e, g in zip(cs, exp, got):
        import re
        kind = re.sub(r"/\d+$", "/{id}", x["url"].split("?")[0])
        kinds[kind] = kinds.get(kind, 0) + 1
        if e["status"] != g["status"]:
            d = f"status api {e['status']} vs site {g['status']} ({g['body'] if g['status'] != 200 else ''})"
        elif e["status"] != 200:
            d = None  # both refused; the wording of the reason may differ
        else:
            d = diff(e["body"], g["body"])
        if d:
            bad += 1
            if bad <= 25:
                print(f"DIFF {x['url'][:110]}{' ' + json.dumps(x['body'])[:200] if 'body' in x else ''}\n     {d}")
    print("checked:", ", ".join(f"{k.replace('/api/', '')} {v}" for k, v in sorted(kinds.items())))
    print(f"{len(cs)} requests, {bad} differ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
