import httpx
import pytest

from nps.http import PoliteClient, RobotsDisallowed


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


def make(handler, **kw):
    clock = FakeClock()
    c = PoliteClient(clock=clock.now, sleep=clock.sleep, transport=httpx.MockTransport(handler), **kw)
    return c, clock


def test_rate_limit_per_host():
    c, clock = make(lambda r: httpx.Response(200, text="x"), check_robots=False, min_interval=2.0)
    c.get("https://a.example/1")
    c.get("https://a.example/2")
    c.get("https://b.example/1")  # different host: no wait
    assert clock.sleeps == [2.0]


def test_retries_then_succeeds():
    calls = {"n": 0}

    def handler(r):
        calls["n"] += 1
        return httpx.Response(503 if calls["n"] < 3 else 200)

    c, clock = make(handler, check_robots=False, min_interval=0, backoff_base=1.0)
    assert c.get("https://a.example/").status_code == 200
    assert calls["n"] == 3
    assert clock.sleeps == [1.0, 2.0]


def test_gives_up_after_max_retries():
    c, _ = make(lambda r: httpx.Response(500), check_robots=False, min_interval=0, max_retries=2)
    assert c.get("https://a.example/").status_code == 500


def test_robots_disallow_and_allow():
    def handler(r):
        if r.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n", headers={"content-type": "text/plain"})
        return httpx.Response(200, text="ok")

    c, _ = make(handler, min_interval=0)
    assert c.get("https://a.example/public").status_code == 200
    with pytest.raises(RobotsDisallowed):
        c.get("https://a.example/private/file.xlsx")


def test_missing_robots_means_allowed():
    c, _ = make(lambda r: httpx.Response(404 if r.url.path == "/robots.txt" else 200), min_interval=0)
    assert c.get("https://a.example/x").status_code == 200


def test_conditional_get_headers_and_user_agent():
    seen = {}

    def handler(r):
        seen.update(r.headers)
        return httpx.Response(304)

    c, _ = make(handler, check_robots=False, min_interval=0)
    assert c.get("https://a.example/", etag='"abc"', last_modified="Mon, 01 Jan 2026 00:00:00 GMT").status_code == 304
    assert seen["if-none-match"] == '"abc"'
    assert "nps-tracker" in seen["user-agent"]
