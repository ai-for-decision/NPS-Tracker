"""Speed: market data changes only when a job runs, so every market answer is cached until the data changes.

- DataVersion: one cheap value that changes whenever market data may have changed (a job started or finished, an
  admin resolved a held-back file, or the server restarted). Everything below is keyed on it, so nothing is ever
  served stale after an update and nothing needs clearing by hand.
- ResponseCache (ASGI middleware): GET answers of an ALLOW-listed set of market endpoints are kept in memory, raw
  and gzip-compressed, with an ETag. Repeat visits get "304 Not Modified" (no body at all). Concurrent first
  requests for the same URL compute once. Anything user-specific is never on the list, and a response that sets a
  cookie is never stored.
- memo(): per-version memoisation for expensive reference data used by several endpoints (instrument master,
  company search index).
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import threading
import time
import uuid
from collections import OrderedDict
from typing import Callable

import sqlalchemy as sa

BOOT = uuid.uuid4().hex[:8]


class DataVersion:
    """`select max(id), count(finished_at)` on run_log (primary-key lookups) at most every `ttl` seconds, plus a local
    counter bumped by in-app writes. Works the same on SQLite and Postgres."""

    def __init__(self, db_factory: Callable, ttl: float = 2.0) -> None:
        self._db_factory, self._ttl = db_factory, ttl
        self._value, self._at, self._bumps = "", 0.0, 0
        self._lock = threading.Lock()

    def bump(self) -> None:
        with self._lock:
            self._bumps += 1
            self._at = 0.0

    def __call__(self) -> str:
        now = time.monotonic()
        if now - self._at < self._ttl and self._value:
            return self._value
        with self._lock:
            if now - self._at < self._ttl and self._value:
                return self._value
            db = self._db_factory()
            rl = db.t.run_log
            with db.engine.connect() as c:
                mx, done = c.execute(sa.select(sa.func.max(rl.c.id), sa.func.count(rl.c.finished_at))).one()
            self._value, self._at = f"{mx or 0}.{done or 0}.{self._bumps}.{BOOT}", now
            return self._value


_memo: dict[tuple, tuple[str, object]] = {}
_memo_lock = threading.Lock()


def memo(name: str, version: str, build: Callable[[], object], *key):
    """Value of build() for this data version; rebuilt once after the data changes."""
    k = (name, *key)
    hit = _memo.get(k)
    if hit and hit[0] == version:
        return hit[1]
    with _memo_lock:
        hit = _memo.get(k)
        if hit and hit[0] == version:
            return hit[1]
        val = build()
        _memo[k] = (version, val)
        return val


class _Entry:
    __slots__ = ("status", "headers", "raw", "gz", "etag", "size")

    def __init__(self, status: int, headers: list[tuple[bytes, bytes]], raw: bytes, etag: str) -> None:
        self.status, self.headers, self.raw, self.etag = status, headers, raw, etag
        self.gz = gzip.compress(raw, 6) if len(raw) >= 512 else None
        self.size = len(raw) + (len(self.gz) if self.gz else 0)


class ResponseCache:
    """Pure ASGI middleware (no per-request thread hop, works with streaming responses elsewhere)."""

    def __init__(self, app, version: DataVersion, allow: tuple[str, ...], max_bytes: int = 128 << 20,
                 max_age: int = 60, registry=None) -> None:
        self.app, self.version, self.allow = app, version, allow
        if registry is not None:
            registry.response_cache = self  # so admin status can show hit counts
        self.max_bytes, self.max_age = max_bytes, max_age
        self._store: OrderedDict[str, _Entry] = OrderedDict()
        self._bytes = 0
        self._version = ""
        self._locks: dict[str, asyncio.Lock] = {}
        self.hits = self.misses = self.not_modified = 0

    def stats(self) -> dict:
        return {"entries": len(self._store), "bytes": self._bytes, "hits": self.hits, "misses": self.misses,
                "not_modified": self.not_modified}

    def clear(self) -> None:
        self._store.clear()
        self._bytes = 0

    def _cacheable(self, scope) -> bool:
        return (scope["type"] == "http" and scope["method"] in ("GET", "HEAD")
                and any(scope["path"] == a or scope["path"].startswith(a + "/") or scope["path"].startswith(a + "?")
                        for a in self.allow))

    async def __call__(self, scope, receive, send):
        if not self._cacheable(scope):
            return await self.app(scope, receive, send)
        version = await asyncio.to_thread(self.version)
        if version != self._version:  # data changed: drop every older answer at once
            self.clear()
            self._version = version
        q = scope.get("query_string", b"").decode()
        qs = "&".join(sorted(q.split("&"))) if q else ""
        key = f"{version}|{scope['path']}?{qs}"
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        entry = self._store.get(key)
        if entry is None:
            lock = self._locks.setdefault(key, asyncio.Lock())
            async with lock:
                entry = self._store.get(key)
                if entry is None:
                    self.misses += 1
                    entry = await self._fill(scope, receive, key)
            self._locks.pop(key, None)
            if isinstance(entry, tuple):
                return await self._replay(entry, send)
            cache_state = b"MISS"
        else:
            self._store.move_to_end(key)
            self.hits += 1
            cache_state = b"HIT"
        if headers.get(b"if-none-match", b"").decode().strip() == entry.etag:
            self.not_modified += 1
            await send({"type": "http.response.start", "status": 304, "headers": [
                (b"etag", entry.etag.encode()), (b"cache-control", self._cc()), (b"x-cache", cache_state)]})
            await send({"type": "http.response.body", "body": b""})
            return
        use_gz = entry.gz is not None and b"gzip" in headers.get(b"accept-encoding", b"")
        body = entry.gz if use_gz else entry.raw
        out = [h for h in entry.headers if h[0] not in (b"content-length", b"content-encoding", b"etag", b"cache-control", b"vary")]
        out += [(b"content-length", str(len(body)).encode()), (b"etag", entry.etag.encode()), (b"cache-control", self._cc()),
                (b"vary", b"accept-encoding"), (b"x-cache", cache_state)]
        if use_gz:
            out.append((b"content-encoding", b"gzip"))
        await send({"type": "http.response.start", "status": entry.status, "headers": out})
        await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else body})

    def _cc(self) -> bytes:
        return f"public, max-age={self.max_age}, stale-while-revalidate=600".encode()

    async def _fill(self, scope, receive, key):
        """Run the endpoint once, without asking it to compress (we keep raw + gzip ourselves)."""
        inner = dict(scope)
        inner["headers"] = [(k, v) for k, v in scope.get("headers", []) if k.lower() not in (b"accept-encoding", b"if-none-match")]
        started: dict = {}
        chunks: list[bytes] = []

        async def capture(msg):
            if msg["type"] == "http.response.start":
                started.update(msg)
            elif msg["type"] == "http.response.body":
                chunks.append(msg.get("body", b""))

        await self.app(inner, receive, capture)
        raw = b"".join(chunks)
        hdrs = list(started.get("headers", []))
        status = started.get("status", 500)
        if status != 200 or any(k.lower() == b"set-cookie" for k, _ in hdrs):
            return (status, hdrs, raw)  # served once, never stored
        etag = '"' + hashlib.blake2b(key.encode() + raw, digest_size=12).hexdigest() + '"'
        entry = _Entry(status, hdrs, raw, etag)
        if entry.size <= self.max_bytes // 4:
            self._store[key] = entry
            self._bytes += entry.size
            while self._bytes > self.max_bytes and self._store:
                _, old = self._store.popitem(last=False)
                self._bytes -= old.size
        return entry

    @staticmethod
    async def _replay(t, send):
        status, hdrs, raw = t
        await send({"type": "http.response.start", "status": status, "headers": hdrs})
        await send({"type": "http.response.body", "body": raw})
