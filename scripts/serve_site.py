"""Preview the hosted site on this computer exactly as GitHub Pages serves it (no server-side code at all).

    uv run python scripts/serve_site.py --web web/out --data site-data --port 8130
    open http://localhost:8130/NPS-Tracker/

Serves the built website under /NPS-Tracker/ and the data files under /NPS-Tracker/data/, and like GitHub Pages
answers /page with page.html.
"""
import argparse
import functools
import http.server
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--web", default="web/out")
ap.add_argument("--data", default="site-data")
ap.add_argument("--base", default="/NPS-Tracker")
ap.add_argument("--port", type=int, default=8130)
a = ap.parse_args()
WEB, DATA = Path(a.web).resolve(), Path(a.data).resolve()


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = path.split("?", 1)[0].split("#", 1)[0]
        if not path.startswith(a.base + "/") and path != a.base:
            return str(WEB / "__none__")
        rel = path[len(a.base):].lstrip("/")
        root, rel = (DATA, rel[5:]) if rel.startswith("data/") else (WEB, rel)
        p = (root / rel).resolve()
        if root not in p.parents and p != root:
            return str(WEB / "__none__")
        if p.is_dir() and (p / "index.html").exists():
            return str(p / "index.html")
        if not p.exists() and p.with_suffix(".html").exists():
            return str(p.with_suffix(".html"))
        return str(p)

    def log_message(self, *args):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
