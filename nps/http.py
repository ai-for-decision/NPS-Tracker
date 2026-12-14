"""Polite HTTP client shared by every scraper.

- At most one request per host every MIN_SECONDS_PER_HOST seconds.
- Descriptive User-Agent.
- Retries with exponential backoff on network errors, 429 and 5xx.
- robots.txt is checked before fetching a path (a missing robots.txt means allowed).
- Conditional GET: pass etag / last_modified from a previous fetch.
"""

from __future__ import annotations

import ssl
from pathlib import Path
import time
import urllib.robotparser
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlsplit

import httpx
import truststore

from nps import config

RETRY_STATUSES = {429, 500, 502, 503, 504}


class RobotsDisallowed(Exception):
    """robots.txt forbids this URL for our User-Agent."""



INTERMEDIATES = Path(__file__).parent / "certs" / "intermediates.pem"


def tls_context() -> ssl.SSLContext:
    """The OS trust store (truststore) with our extra public intermediates added as trust anchors."""
    ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if INTERMEDIATES.exists():
        ctx.load_verify_locations(cafile=str(INTERMEDIATES))
    return ctx

@dataclass
class PoliteClient:
    min_interval: float = config.MIN_SECONDS_PER_HOST
    max_retries: int = config.MAX_RETRIES
    backoff_base: float = config.BACKOFF_BASE_S
    timeout: float = config.REQUEST_TIMEOUT_S
    user_agent: str = config.USER_AGENT
    check_robots: bool = True
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    transport: httpx.BaseTransport | None = None
    _last_hit: dict[str, float] = field(default_factory=dict)
    _robots: dict[str, urllib.robotparser.RobotFileParser | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Verify TLS with the OS trust store, plus the public intermediate certificates some sources forget to
        # send (nps/certs/intermediates.pem; e.g. LIC). macOS fetches those itself; Linux (GitHub's servers) doesn't.
        # Never verify=False.
        self._client = httpx.Client(
            headers={"User-Agent": self.user_agent},
            timeout=self.timeout,
            follow_redirects=True,
            transport=self.transport,
            verify=tls_context(),
        )

    # -- politeness -------------------------------------------------------
    def _wait_for_host(self, host: str) -> None:
        last = self._last_hit.get(host)
        if last is not None:
            wait = self.min_interval - (self.clock() - last)
            if wait > 0:
                self.sleep(wait)
        self._last_hit[host] = self.clock()

    def robots_allows(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            rp: urllib.robotparser.RobotFileParser | None = None
            try:
                resp = self._raw_get(base + "/robots.txt")
                if resp.status_code == 200 and "html" not in resp.headers.get("content-type", ""):
                    rp = urllib.robotparser.RobotFileParser()
                    rp.parse(resp.text.splitlines())
            except httpx.HTTPError:
                rp = None  # unreachable robots.txt: treat as no rules
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.user_agent, url)

    # -- fetching ---------------------------------------------------------
    def _raw_get(self, url: str, headers: dict[str, str] | None = None) -> httpx.Response:
        host = urlsplit(url).netloc
        attempt = 0
        while True:
            self._wait_for_host(host)
            try:
                resp = self._client.get(url, headers=headers)
                if resp.status_code not in RETRY_STATUSES or attempt >= self.max_retries:
                    return resp
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
            self.sleep(self.backoff_base * (2**attempt))
            attempt += 1

    def get(
        self, url: str, *, etag: str | None = None, last_modified: str | None = None
    ) -> httpx.Response:
        if self.check_robots and not self.robots_allows(url):
            raise RobotsDisallowed(url)
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        return self._raw_get(url, headers=headers or None)

    def post(self, url: str, data: dict | None = None, headers: dict[str, str] | None = None,
             json: dict | None = None, content: str | bytes | None = None) -> httpx.Response:
        """Polite form POST (same per-host spacing, robots check and retries as GET). For list endpoints only."""
        if self.check_robots and not self.robots_allows(url):
            raise RobotsDisallowed(url)
        host = urlsplit(url).netloc
        attempt = 0
        while True:
            self._wait_for_host(host)
            try:
                resp = self._client.post(url, data=data, json=json, content=content, headers=headers)
                if resp.status_code not in RETRY_STATUSES or attempt >= self.max_retries:
                    return resp
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
            self.sleep(self.backoff_base * (2**attempt))
            attempt += 1

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
