"""sources/http.py: the polite client in detail (redirects, robots.txt, cache, errors, stats).

The hard-rule view of the same client is in tests/hard_rules/test_no_scraping.py (rule 3) and
tests/hard_rules/test_polite_crawling.py (rule 5).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path

import httpx
import pytest

from jobhunter.sources import http as http_module
from jobhunter.sources.base import (
    FetchError,
    HttpGetter,
    NotReadSystemError,
    OffFeedRedirect,
    SystemClock,
)
from jobhunter.sources.domains import registrable_domain
from jobhunter.sources.http import DomainGate, PoliteClient
from tests.sources.conftest import (
    PUBLIC_IP,
    FakeClock,
    FakeSite,
    MakeClient,
    http_config,
    public_resolve,
)

ACME = "https://careers.acme-analytics.example"
ROBOTS = f"{ACME}/robots.txt"
PAGE = f"{ACME}/jobs"


def fetch_error(client: PoliteClient, url: str) -> FetchError:
    with pytest.raises(FetchError) as caught:
        client.get(url)
    return caught.value


# ---------------------------------------------------------------- basics


def test_get_reads_robots_first_then_the_page(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, text="<p>open roles</p>", headers={"content-type": "text/html"})
    client = make_client()
    result = client.get(PAGE, accept="text/html")
    assert result.url == PAGE
    assert result.status == 200
    assert result.body == b"<p>open roles</p>"
    assert result.content_type == "text/html"
    assert not result.from_cache
    assert fake_site.urls() == [ROBOTS, PAGE]
    assert fake_site.calls[1].request.headers["accept"] == "text/html"
    stats = client.stats()
    assert stats["requests"] == 2
    assert stats["robots_fetches"] == 1
    assert stats["cache_hits"] == 0
    assert stats["retries"] == 0


def test_client_is_an_http_getter(make_client: MakeClient) -> None:
    client: HttpGetter = make_client()
    assert callable(client.get)


def test_context_manager_closes(tmp_path: Path, fake_clock: FakeClock) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    with PoliteClient(http_config(), tmp_path, fake_clock, transport, public_resolve) as client:
        client.get(PAGE)
    with pytest.raises(RuntimeError):
        client.get(f"{ACME}/other")


def test_no_cookie_and_no_auth_header_ever(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(
        ROBOTS, httpx.Response(200, text="", headers={"set-cookie": "session=abc; Path=/"})
    )
    fake_site.add(PAGE, httpx.Response(200, text="x", headers={"set-cookie": "id=1; Path=/"}))
    client = make_client(cache_ttl_minutes=0)
    client.get(PAGE)
    client.get(f"{ACME}/jobs/2")
    for call in fake_site.calls:
        assert "cookie" not in call.request.headers
        assert "authorization" not in call.request.headers


def test_environment_credentials_are_not_used(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    netrc = tmp_path / "netrc"
    netrc.write_text("machine careers.acme-analytics.example login asha password pw\n")
    monkeypatch.setenv("NETRC", str(netrc))
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.acme.example:3128")
    make_client().get(PAGE)
    assert all("authorization" not in call.request.headers for call in fake_site.calls)


def test_invalid_url_for_httpx_is_bad_url(fake_site: FakeSite, make_client: MakeClient) -> None:
    error = fetch_error(make_client(), f"{ACME}/jobs\x00x")
    assert error.kind == "bad_url"
    assert PAGE not in fake_site.urls()


def test_an_invalid_url_raised_while_sending_is_bad_url(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """httpx.InvalidURL is not an httpx.HTTPError: it must still become a FetchError."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.InvalidURL("refused by the transport")

    fake_site.add(PAGE, refuse)
    assert fetch_error(make_client(), PAGE).kind == "bad_url"
    assert fake_site.urls() == [ROBOTS, PAGE]  # not retried


def test_ipv6_literal_host(fake_site: FakeSite, make_client: MakeClient) -> None:
    origin = "http://[2606:2800:220:1::1]:8080"
    fake_site.add(f"{origin}/robots.txt", text="User-agent: *\nDisallow: /private\n")
    fake_site.add(f"{origin}/jobs", text="ok")
    client = make_client()
    assert client.get(f"{origin}/jobs").body == b"ok"
    assert fetch_error(client, f"{origin}/private").kind == "robots_disallowed"


# ---------------------------------------------------------------- redirects


def test_redirect_is_followed_and_each_hop_checked(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, status_code=301, headers={"location": "/jobs/"})
    fake_site.add(
        f"{ACME}/jobs/", status_code=302, headers={"location": "https://jobs.acme.example/all"}
    )
    fake_site.add("https://jobs.acme.example/all", text="list")
    result = make_client().get(PAGE)
    assert result.url == "https://jobs.acme.example/all"
    assert result.body == b"list"
    assert fake_site.urls() == [
        ROBOTS,
        PAGE,
        f"{ACME}/jobs/",
        "https://jobs.acme.example/robots.txt",
        "https://jobs.acme.example/all",
    ]


def test_redirect_to_a_robots_disallowed_path(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(ROBOTS, text="User-agent: *\nDisallow: /secret\n")
    fake_site.add(PAGE, status_code=302, headers={"location": "/secret/list"})
    assert fetch_error(make_client(), PAGE).kind == "robots_disallowed"
    assert f"{ACME}/secret/list" not in fake_site.urls()


@pytest.mark.parametrize(
    ("location", "kind"),
    [
        ("ftp://files.acme.example/jobs", "bad_url"),
        ("http://127.0.0.1:8100/api", "not_public_host"),
        ("http://169.254.169.254/latest", "not_public_host"),
        ("https://user:pw@acme.example/", "bad_url"),
    ],
)
def test_redirect_to_a_bad_target(
    fake_site: FakeSite, make_client: MakeClient, location: str, kind: str
) -> None:
    fake_site.add(PAGE, status_code=302, headers={"location": location})
    assert fetch_error(make_client(), PAGE).kind == kind
    assert fake_site.urls() == [ROBOTS, PAGE]


def test_redirect_to_a_host_whose_dns_is_private(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    def resolve(host: str) -> list[str]:
        return ["10.0.0.7"] if host == "internal.acme.example" else [PUBLIC_IP]

    fake_site.add(PAGE, status_code=307, headers={"location": "https://internal.acme.example/"})
    assert fetch_error(make_client(resolve=resolve), PAGE).kind == "not_public_host"
    assert fake_site.urls() == [ROBOTS, PAGE]


def test_too_many_redirects(fake_site: FakeSite, make_client: MakeClient) -> None:
    for n in range(5):
        fake_site.add(f"{ACME}/r{n}", status_code=302, headers={"location": f"/r{n + 1}"})
    error = fetch_error(make_client(max_redirects=2), f"{ACME}/r0")
    assert error.kind == "too_many_redirects"
    assert fake_site.urls() == [ROBOTS, f"{ACME}/r0", f"{ACME}/r1", f"{ACME}/r2"]


def test_redirect_without_location(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, status_code=302)
    error = fetch_error(make_client(), PAGE)
    assert (error.kind, error.status) == ("http_4xx", 302)


# ---------------------------------------------------------------- robots.txt


def test_robots_read_once_per_scheme_and_host(fake_site: FakeSite, make_client: MakeClient) -> None:
    client = make_client()
    client.get(f"{ACME}/a")
    client.get(f"{ACME}/b")
    client.get("http://careers.acme-analytics.example/c")
    client.get("https://jobs.acme-analytics.example/d")
    robots = [url for url in fake_site.urls() if url.endswith("/robots.txt")]
    assert robots == [
        ROBOTS,
        "http://careers.acme-analytics.example/robots.txt",
        "https://jobs.acme-analytics.example/robots.txt",
    ]
    assert client.stats()["robots_fetches"] == 3


def test_robots_unreachable_skips_host_for_the_run(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, status_code=503)
    client = make_client(max_retries=0)
    assert fetch_error(client, PAGE).kind == "robots_unreachable"
    assert fetch_error(client, f"{ACME}/other").kind == "robots_unreachable"
    assert fake_site.urls() == [ROBOTS]


def test_robots_unreachable_is_not_kept_on_disk(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, httpx.Response(503), httpx.Response(200, text=""))
    cache = tmp_path / "c"
    assert fetch_error(make_client(cache, max_retries=0), PAGE).kind == "robots_unreachable"
    make_client(cache, max_retries=0).get(PAGE)  # next run asks again and succeeds
    assert fake_site.urls() == [ROBOTS, ROBOTS, PAGE]


def test_robots_401_means_no_rules_and_no_login_block(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, status_code=401)
    fake_site.add(PAGE, text="ok")
    assert make_client().get(PAGE).body == b"ok"


def test_robots_redirect_is_followed(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(
        ROBOTS,
        status_code=301,
        headers={"location": "https://www.acme-analytics.example/robots.txt"},
    )
    fake_site.add(
        "https://www.acme-analytics.example/robots.txt", text="User-agent: *\nDisallow: /jobs\n"
    )
    assert fetch_error(make_client(), PAGE).kind == "robots_disallowed"


def test_robots_redirect_loop_denies(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(ROBOTS, status_code=302, headers={"location": "/robots.txt"})
    assert fetch_error(make_client(max_redirects=1), PAGE).kind == "robots_unreachable"


def test_robots_redirect_to_denied_domain_denies(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(
        ROBOTS, status_code=302, headers={"location": "https://www.linkedin.com/robots.txt"}
    )
    assert fetch_error(make_client(), PAGE).kind == "robots_unreachable"
    assert all("linkedin" not in url for url in fake_site.urls())


def test_robots_kept_on_disk_for_robots_cache_hours(
    tmp_path: Path, fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, text="User-agent: *\nDisallow: /private\n")
    cache = tmp_path / "c"
    make_client(cache, cache_ttl_minutes=0).get(PAGE)
    fake_clock.advance(23 * 3600)
    second = make_client(cache, cache_ttl_minutes=0)
    assert fetch_error(second, f"{ACME}/private").kind == "robots_disallowed"
    assert fake_site.urls().count(ROBOTS) == 1
    fake_clock.advance(2 * 3600)
    make_client(cache, cache_ttl_minutes=0).get(f"{ACME}/x")
    assert fake_site.urls().count(ROBOTS) == 2


def test_broken_robots_cache_file_is_refetched(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    cache = tmp_path / "c"
    make_client(cache).get(PAGE)
    for path in (cache / "robots").glob("*.json"):
        path.write_text("{not json")
    make_client(cache, cache_ttl_minutes=0).get(PAGE)
    assert fake_site.urls().count(ROBOTS) == 2


def test_robots_network_error_denies(fake_site: FakeSite, make_client: MakeClient) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    fake_site.add(ROBOTS, refuse)
    client = make_client(max_retries=1)
    assert fetch_error(client, PAGE).kind == "robots_unreachable"
    assert fake_site.urls() == [ROBOTS, ROBOTS]


# ---------------------------------------------------------------- cache


def test_cache_is_used_within_ttl(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, text="first")
    client = make_client()
    client.get(PAGE)
    again = client.get(PAGE)
    assert again.from_cache
    assert again.body == b"first"
    assert fake_site.urls() == [ROBOTS, PAGE]
    assert client.stats()["cache_hits"] == 1


def test_cache_survives_a_new_client(
    tmp_path: Path, fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, text="first")
    cache = tmp_path / "c"
    make_client(cache).get(PAGE)
    fake_clock.advance(59 * 60)
    assert make_client(cache).get(PAGE).from_cache
    fake_clock.advance(2 * 60)
    assert not make_client(cache).get(PAGE).from_cache
    assert fake_site.urls().count(PAGE) == 2


def test_conditional_request_and_304(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(
        PAGE,
        httpx.Response(
            200,
            text="body v1",
            headers={"etag": '"v1"', "last-modified": "Tue, 15 Dec 2026 10:00:00 GMT"},
        ),
        httpx.Response(304, headers={"etag": '"v1b"'}),
        httpx.Response(304),
    )
    client = make_client()
    client.get(PAGE)
    fake_clock.advance(61 * 60)
    result = client.get(PAGE)
    conditional = fake_site.calls[-1].request.headers
    assert conditional["if-none-match"] == '"v1"'
    assert conditional["if-modified-since"] == "Tue, 15 Dec 2026 10:00:00 GMT"
    assert (result.status, result.body, result.from_cache) == (200, b"body v1", True)
    assert client.stats()["not_modified"] == 1
    # The 304 refreshed the entry: within the TTL again, and the new etag is sent next time.
    assert client.get(PAGE).from_cache
    assert fake_site.urls().count(PAGE) == 2
    fake_clock.advance(61 * 60)
    client.get(PAGE)
    assert fake_site.calls[-1].request.headers["if-none-match"] == '"v1b"'


def test_200_after_ttl_replaces_the_cache(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, httpx.Response(200, text="v1"), httpx.Response(200, text="v2"))
    client = make_client()
    client.get(PAGE)
    fake_clock.advance(61 * 60)
    assert client.get(PAGE).body == b"v2"
    assert "if-none-match" not in fake_site.calls[-1].request.headers  # v1 had no validators
    assert client.get(PAGE).body == b"v2"
    assert fake_site.urls().count(PAGE) == 2


def test_ttl_zero_always_asks(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, httpx.Response(200, text="v1", headers={"etag": "e1"}), httpx.Response(304))
    client = make_client(cache_ttl_minutes=0)
    client.get(PAGE)
    assert client.get(PAGE).body == b"v1"
    assert fake_site.urls().count(PAGE) == 2


def test_redirected_url_is_cached_with_its_final_url(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, status_code=301, headers={"location": f"{ACME}/jobs/all"})
    fake_site.add(f"{ACME}/jobs/all", httpx.Response(200, text="all", headers={"etag": "e"}))
    client = make_client()
    client.get(PAGE)
    cached = client.get(PAGE)
    assert (cached.url, cached.from_cache) == (f"{ACME}/jobs/all", True)
    fake_clock.advance(61 * 60)
    client.get(PAGE)
    # No conditional header on the redirecting URL: its validators belong to another URL.
    assert "if-none-match" not in fake_site.calls[-2].request.headers


def test_cache_files_hold_no_cookies(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, httpx.Response(200, text="x", headers={"set-cookie": "sid=secret1"}))
    cache = tmp_path / "c"
    make_client(cache).get(PAGE)
    stored = [path.read_bytes() for path in cache.rglob("*") if path.is_file()]
    assert stored
    assert all(b"secret1" not in data and b"cookie" not in data.lower() for data in stored)
    meta = [json.loads(p.read_text()) for p in (cache / "pages").glob("*.json")]
    assert set(meta[0]) == {
        "url",
        "final_url",
        "status",
        "content_type",
        "etag",
        "last_modified",
        "fetched_at",
    }


def test_broken_or_foreign_cache_entry_is_ignored(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    cache = tmp_path / "c"
    make_client(cache).get(PAGE)
    meta_path = next((cache / "pages").glob("*.json"))
    meta = json.loads(meta_path.read_text())
    meta["url"] = f"{ACME}/someone-else"
    meta_path.write_text(json.dumps(meta))
    assert not make_client(cache).get(PAGE).from_cache
    meta_path.write_text("{broken")
    assert not make_client(cache).get(PAGE).from_cache


def test_cache_write_failure_is_not_fatal(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient, caplog: pytest.LogCaptureFixture
) -> None:
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    fake_site.add(PAGE, text="ok")
    with caplog.at_level(logging.WARNING):
        assert make_client(blocker).get(PAGE).body == b"ok"
    assert "http cache write failed" in caplog.text


def test_cached_final_url_on_newly_denied_domain(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, status_code=302, headers={"location": "https://jobs.portal-x.example/a"})
    fake_site.add("https://jobs.portal-x.example/a", text="x")
    cache = tmp_path / "c"
    make_client(cache).get(PAGE)
    later = make_client(cache, extra_denied_domains=["portal-x.example"])
    assert fetch_error(later, PAGE).kind == "denied_domain"


def test_only_200_is_cached(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, status_code=204)
    client = make_client()
    assert client.get(PAGE).status == 204
    client.get(PAGE)
    assert fake_site.urls().count(PAGE) == 2


def test_unexpected_304_is_an_error(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, status_code=304)
    error = fetch_error(make_client(), PAGE)
    assert (error.kind, error.status) == ("http_4xx", 304)


# ---------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("status", "kind"),
    [(404, "http_404"), (410, "http_4xx"), (400, "http_4xx"), (418, "http_4xx")],
)
def test_client_errors(
    fake_site: FakeSite, make_client: MakeClient, status: int, kind: str
) -> None:
    fake_site.add(PAGE, status_code=status)
    client = make_client()
    error = fetch_error(client, PAGE)
    assert (error.kind, error.status) == (kind, status)
    assert fake_site.urls().count(PAGE) == 1  # never retried
    assert client.stats()[kind] == 1


@pytest.mark.parametrize("status", [401, 403])
def test_login_required_blocks_the_domain_for_the_run(
    fake_site: FakeSite, make_client: MakeClient, status: int
) -> None:
    fake_site.add(PAGE, status_code=status)
    client = make_client()
    assert fetch_error(client, PAGE).kind == "login_required"
    asked = len(fake_site.calls)
    assert fetch_error(client, f"{ACME}/other").kind == "login_required"
    assert fetch_error(client, "https://jobs.acme-analytics.example/x").kind == "login_required"
    assert len(fake_site.calls) == asked
    client.get("https://other-company.example/jobs")  # other domains are not affected


def test_5xx_is_retried_then_fails(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, status_code=502)
    client = make_client()
    error = fetch_error(client, PAGE)
    assert (error.kind, error.status) == ("http_5xx", 502)
    assert fake_site.urls().count(PAGE) == 3
    assert client.stats()["retries"] == 2


def test_5xx_then_success(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, httpx.Response(503), httpx.Response(200, text="ok"))
    assert make_client().get(PAGE).body == b"ok"


def test_429_after_all_retries_is_rate_limited(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, status_code=429)
    assert fetch_error(make_client(max_retries=1), PAGE).kind == "rate_limited"


def test_backoff_doubles_without_retry_after(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, status_code=500)
    fetch_error(make_client(max_retries=3, backoff_seconds=3, max_backoff_seconds=10), PAGE)
    assert [s for s in fake_clock.slept if s in (3, 6, 10)] == [3, 6, 10]


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("7", 7.0),
        ("600", 60.0),  # capped at max_backoff_seconds
        ("Wed, 16 Dec 2026 02:00:14 GMT", 12.0),  # now is 02:00:02 (start + one 2 s gap)
        ("Wed, 16 Dec 2026 01:00:00 GMT", 0.0),  # in the past
        ("soon", 2.0),  # unreadable: the normal back-off
        ("Wed, 16 Dec 2026 02:00:12", 2.0),  # no zone: unreadable
    ],
)
def test_retry_after(
    fake_clock: FakeClock,
    fake_site: FakeSite,
    make_client: MakeClient,
    header: str,
    expected: float,
) -> None:
    fake_site.add(
        PAGE, httpx.Response(429, headers={"retry-after": header}), httpx.Response(200, text="ok")
    )
    make_client().get(PAGE)
    # slept[0] is the 2 second gap after robots.txt; slept[1] is the wait after the 429.
    assert fake_clock.slept[1] == pytest.approx(expected, abs=0.01)


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (httpx.ConnectTimeout, "timeout"),
        (httpx.ReadTimeout, "timeout"),
        (httpx.ConnectError, "network"),
        (httpx.RemoteProtocolError, "network"),
    ],
)
def test_transport_errors_are_retried(
    fake_site: FakeSite, make_client: MakeClient, error: type[httpx.TransportError], kind: str
) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise error("boom", request=request)

    fake_site.add(PAGE, fail)
    client = make_client()
    assert fetch_error(client, PAGE).kind == kind
    assert fake_site.urls().count(PAGE) == 3
    assert client.stats()[kind] == 1


def test_transport_error_then_success(fake_site: FakeSite, make_client: MakeClient) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    fake_site.add(PAGE, fail, httpx.Response(200, text="ok"))
    assert make_client().get(PAGE).body == b"ok"


def test_circuit_opens_after_failures_in_a_row(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(f"{ACME}/a", status_code=500)
    client = make_client(max_retries=0, host_failure_limit=3)
    kinds = [fetch_error(client, f"{ACME}/a").kind for _ in range(3)]
    assert kinds == ["http_5xx"] * 3
    asked = len(fake_site.calls)
    assert fetch_error(client, f"{ACME}/b").kind == "host_circuit_open"
    assert fetch_error(client, "https://jobs.acme-analytics.example/c").kind == "host_circuit_open"
    assert len(fake_site.calls) == asked
    client.get("https://other-company.example/jobs")


def test_success_resets_the_failure_count(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(f"{ACME}/bad", status_code=500)
    fake_site.add(f"{ACME}/good", text="ok")
    client = make_client(max_retries=0, host_failure_limit=2)
    fetch_error(client, f"{ACME}/bad")
    client.get(f"{ACME}/good")
    # Without the reset this would be host_circuit_open.
    assert fetch_error(client, f"{ACME}/bad").kind == "http_5xx"


def test_too_large_by_content_length(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, content=b"x" * (1024 * 1024 + 1))
    client = make_client(max_response_mb=1)
    error = fetch_error(client, PAGE)
    assert error.kind == "too_large"
    assert fake_site.urls().count(PAGE) == 1  # never retried


def test_too_large_while_streaming(fake_site: FakeSite, make_client: MakeClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(40):
            yield b"y" * 32 * 1024

    fake_site.add(PAGE, lambda request: httpx.Response(200, content=chunks()))
    error = fetch_error(make_client(max_response_mb=1), PAGE)
    assert error.kind == "too_large"


@pytest.mark.parametrize(
    ("error", "kind"), [(httpx.ReadTimeout, "timeout"), (httpx.ReadError, "network")]
)
def test_error_while_reading_the_body(
    fake_site: FakeSite, make_client: MakeClient, error: type[httpx.TransportError], kind: str
) -> None:
    def broken() -> Iterator[bytes]:
        yield b"part"
        raise error("cut")

    fake_site.add(PAGE, lambda request: httpx.Response(200, content=broken()))
    assert fetch_error(make_client(max_retries=0), PAGE).kind == kind


def test_logs_hold_host_status_and_kind_only(
    fake_site: FakeSite, make_client: MakeClient, caplog: pytest.LogCaptureFixture
) -> None:
    secret_url = f"{ACME}/jobs?token=tok-123&email=asha"
    fake_site.add(secret_url, httpx.Response(404, text="BODY-SECRET"))
    fake_site.add(f"{ACME}/ok?key=k-456", text="BODY-OK")
    client = make_client()
    with caplog.at_level(logging.DEBUG, logger="jobhunter.sources"):
        fetch_error(client, secret_url)
        client.get(f"{ACME}/ok?key=k-456")
    assert "careers.acme-analytics.example" in caplog.text
    assert "http_404" in caplog.text
    for secret in ("tok-123", "asha", "k-456", "BODY-SECRET", "BODY-OK", "/jobs", "/ok"):
        assert secret not in caplog.text


def test_stats_count_error_kinds(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, status_code=404)
    client = make_client()
    fetch_error(client, PAGE)
    fetch_error(client, "https://www.linkedin.com/jobs")
    fetch_error(client, "ftp://acme.example/")
    stats = client.stats()
    assert (stats["http_404"], stats["denied_domain"], stats["bad_url"]) == (1, 1, 1)
    assert set(stats) >= {"requests", "cache_hits", "retries", "not_modified", "robots_fetches"}


def test_failed_cache_write_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_site: FakeSite, make_client: MakeClient
) -> None:
    def refuse(src: str, dst: object) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(http_module.os, "replace", refuse)
    cache = tmp_path / "c"
    assert make_client(cache).get(PAGE).body == b"ok"
    assert [path for path in cache.rglob("*") if path.is_file()] == []


def test_a_body_that_drips_too_slowly_times_out(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    def drip() -> Iterator[bytes]:
        for _ in range(10):
            fake_clock.advance(25)
            yield b"."

    fake_site.add(PAGE, lambda request: httpx.Response(200, content=drip()))
    error = fetch_error(make_client(max_retries=0, timeout_seconds=20), PAGE)
    assert error.kind == "timeout"


def test_cache_entry_without_time_zone_is_stale(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    cache = tmp_path / "c"
    make_client(cache).get(PAGE)
    meta_path = next((cache / "pages").glob("*.json"))
    meta = json.loads(meta_path.read_text())
    meta["fetched_at"] = "2026-12-16T02:00:00"
    meta_path.write_text(json.dumps(meta))
    assert not make_client(cache).get(PAGE).from_cache


# ---------------------------------------------------------------- one gate for the process


def gaps(times: list[float]) -> list[float]:
    return [later - earlier for earlier, later in pairwise(sorted(times))]


def test_two_clients_in_two_threads_share_the_gap(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    first, second = make_client(tmp_path / "one"), make_client(tmp_path / "two")

    def read(client: PoliteClient, name: str) -> None:
        for n in range(3):
            client.get(f"{ACME}/jobs/{name}{n}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        done = [pool.submit(read, first, "a"), pool.submit(read, second, "b")]
    for future in done:
        future.result()
    assert len(fake_site.calls) == 8  # two robots.txt reads and six pages
    assert min(gaps(fake_site.times())) >= 2.0


GLOBEX = "https://jobs.globex-hiring.example"


def _slow_site() -> tuple[httpx.MockTransport, dict[str, int]]:
    """A site that holds each request for 20 ms of real time and counts requests in flight."""
    guard = threading.Lock()
    in_flight: dict[str, int] = {}
    most: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        domain = registrable_domain(request.url.host)
        with guard:
            in_flight[domain] = in_flight.get(domain, 0) + 1
            most[domain] = max(most.get(domain, 0), in_flight[domain])
        time.sleep(0.02)  # real time, so threads that are not held back really overlap
        with guard:
            in_flight[domain] -= 1
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200)

    return httpx.MockTransport(handler), most


def test_one_domain_never_has_two_requests_in_flight(tmp_path: Path) -> None:
    # Fails when the request is sent outside the domain's lock (hard rule 5).
    clock = FakeClock()
    transport, most = _slow_site()
    sites = [ACME, ACME, ACME, GLOBEX, GLOBEX]
    clients = [
        PoliteClient(
            http_config(), tmp_path / str(n), clock, transport=transport, resolve=public_resolve
        )
        for n in range(len(sites))
    ]

    def read(client: PoliteClient, site: str, n: int) -> None:
        for i in range(2):
            client.get(f"{site}/jobs/{n}-{i}")

    with ThreadPoolExecutor(max_workers=len(sites)) as pool:
        done = [pool.submit(read, clients[n], site, n) for n, site in enumerate(sites)]
        for future in done:
            future.result()
    for client in clients:
        client.close()
    assert most == {"acme-analytics.example": 1, "globex-hiring.example": 1}


def test_two_domains_may_run_at_the_same_time(tmp_path: Path) -> None:
    # The gate is per domain: each handler waits (up to 5 s) for the other domain's request.
    meet = threading.Barrier(2, timeout=5)

    def handler(request: httpx.Request) -> httpx.Response:
        meet.wait()
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200)

    def read(site: str) -> int:
        client = PoliteClient(
            http_config(),
            tmp_path / registrable_domain(site.split("//")[1]),
            FakeClock(),
            transport=httpx.MockTransport(handler),
            resolve=public_resolve,
        )
        with client:
            return client.get(f"{site}/jobs").status

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [f.result() for f in [pool.submit(read, ACME), pool.submit(read, GLOBEX)]]
    assert results == [200, 200]


def test_a_new_client_waits_for_the_last_request_of_an_old_one(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    make_client().get(f"{ACME}/a")
    make_client().get("https://jobs.acme-analytics.example/b")  # same registrable domain
    assert min(gaps(fake_site.times())) >= 2.0
    assert sum(fake_clock.slept) >= 3 * 2.0


def test_a_crawl_delay_holds_for_every_client_and_the_largest_wins(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, text="User-agent: *\nCrawl-delay: 6\n")
    sister = "https://jobs.acme-analytics.example"
    fake_site.add(f"{sister}/robots.txt", text="User-agent: *\nCrawl-delay: 3\n")
    make_client().get(f"{ACME}/a")
    other = make_client()
    other.get(f"{sister}/b")  # its own robots.txt asks for less: the 6 seconds still hold
    other.get(f"{sister}/c")
    assert min(gaps(fake_site.times())) >= 6.0


def test_clients_on_different_clocks_do_not_share_times(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    make_client().get(f"{ACME}/a")
    other_clock = FakeClock()
    with PoliteClient(
        http_config(),
        tmp_path / "other",
        other_clock,
        transport=httpx.MockTransport(fake_site.handler),
        resolve=public_resolve,
    ) as other:
        other.get(f"{ACME}/b")
    assert other_clock.slept == [2.0]  # only its own robots.txt read before the page


class _SharedTime(SystemClock):
    """A SystemClock whose time is fake and shared by every instance, like the real one."""

    elapsed = 0.0

    def monotonic(self) -> float:
        return _SharedTime.elapsed

    def sleep(self, seconds: float) -> None:
        _SharedTime.elapsed += seconds


def test_every_system_clock_reads_one_timeline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_SharedTime, "elapsed", 100.0)
    gate = DomainGate()
    with gate.turn("acme-analytics.example", _SharedTime(), 2.0):
        pass
    with gate.turn("acme-analytics.example", _SharedTime(), 2.0):  # a new clock, one run later
        assert _SharedTime.elapsed == 102.0


# ---------------------------------------------------------------- the URL as it is sent


@pytest.mark.parametrize(
    ("given", "sent"),
    [
        (f"{ACME}/./jobs/1", f"{ACME}/jobs/1"),
        (f"{ACME}/x/../jobs/2", f"{ACME}/jobs/2"),
        (f"{ACME}/x/%2e%2e/jobs/3", f"{ACME}/jobs/3"),
        (f"{ACME}/x/%2E%2E/jobs/4", f"{ACME}/jobs/4"),
        (f"{ACME}/%6Aobs/5", f"{ACME}/jobs/5"),
        (f"{ACME}/a b/%C3%BC?q=%2e%2e", f"{ACME}/a%20b/%C3%BC?q=%2e%2e"),  # query left as it is
        (f"{ACME}/a%2Fb/../c", f"{ACME}/c"),  # an escaped slash stays part of its segment
        ("https://Careers.Acme-Analytics.Example:443/x", f"{ACME}/x"),
    ],
)
def test_the_url_is_checked_as_httpx_sends_it(given: str, sent: str) -> None:
    assert http_module._as_sent(given) == sent
    assert http_module._as_sent(sent) == sent
    assert str(httpx.URL(sent)) == sent


def test_a_url_httpx_cannot_read_is_bad_url() -> None:
    with pytest.raises(FetchError) as caught:
        http_module._as_sent("http://[::1")
    assert caught.value.kind == "bad_url"


def test_one_page_in_two_spellings_is_one_cache_entry(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    client = make_client()
    client.get(f"{ACME}/x/../jobs")
    again = client.get(PAGE)
    assert again.from_cache and again.url == PAGE
    assert fake_site.urls() == [ROBOTS, PAGE]


# ---------------------------------------------------------------- not-read systems (ADR-012 8)

WORKDAY = "https://acmeanalytics.wd5.myworkdayjobs.com/en-US/External_Careers"
NOT_READ_HOSTS = ("myworkdayjobs.com", "myworkdaysite.com", "smartrecruiters", "keka", "darwinbox")


def not_read_error(client: PoliteClient, url: str) -> NotReadSystemError:
    with pytest.raises(NotReadSystemError) as caught:
        client.get(url)
    return caught.value


def not_read_calls(site: FakeSite) -> list[str]:
    return [url for url in site.urls() if any(host in url for host in NOT_READ_HOSTS)]


@pytest.mark.parametrize(
    ("target", "system"),
    [
        (WORKDAY, "workday"),
        ("https://acmeanalytics.wd1.myworkdaysite.com/recruiting/acme/careers", "workday"),
        ("https://careers.smartrecruiters.com/AcmeAnalytics", "smartrecruiters"),
        ("https://jobs.smartrecruiters.com/AcmeAnalytics/7439102-data-engineer", "smartrecruiters"),
        ("https://acmeanalytics.keka.com/careers/", "keka"),
        ("https://acmeanalytics.darwinbox.in/ms/candidate/careers", "darwinbox"),
    ],
)
@pytest.mark.parametrize("status", sorted(http_module.REDIRECT_STATUSES))
def test_a_redirect_onto_a_not_read_system_is_never_followed(
    fake_site: FakeSite, make_client: MakeClient, target: str, system: str, status: int
) -> None:
    fake_site.add(PAGE, status_code=status, headers={"location": target})
    client = make_client()
    error = not_read_error(client, PAGE)
    assert (error.kind, error.system, error.url) == ("not_read_system", system, target)
    assert fake_site.urls() == [ROBOTS, PAGE]  # neither the target nor its robots.txt
    assert client.stats()["not_read_system"] == 1


def test_a_two_hop_chain_ending_on_workday_stops_before_workday(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(PAGE, status_code=301, headers={"location": "https://jobs.acme.example/open"})
    fake_site.add("https://jobs.acme.example/open", status_code=302, headers={"location": WORKDAY})
    error = not_read_error(make_client(), PAGE)
    assert (error.system, error.url) == ("workday", WORKDAY)
    assert fake_site.urls() == [
        ROBOTS,
        PAGE,
        "https://jobs.acme.example/robots.txt",
        "https://jobs.acme.example/open",
    ]


def test_a_url_on_a_not_read_system_is_never_requested(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    error = not_read_error(make_client(), WORKDAY)
    assert (error.kind, error.system, error.url) == ("not_read_system", "workday", WORKDAY)
    assert fake_site.urls() == []


@pytest.mark.parametrize(
    "spelling",
    [
        "https://AcmeAnalytics.WD5.MyWorkdayJobs.com/External",
        "https://acmeanalytics.wd5.myworkdayjobs.com./External",
        "https://acmeanalytics.wd5.myworkdayjobs.com:443/External",
        "https://acmeanalytics.wd5.ｍｙｗｏｒｋｄａｙｊｏｂｓ.com/External",  # full-width letters
        "https://acmeanalytics。wd5。myworkdayjobs。com/External",  # ideographic full stops
        "//acmeanalytics.wd5.myworkdayjobs.com/External",
        "HTTPS://ACMEANALYTICS.KEKA.COM/careers#/jobs",
        "https://acmeanalytics.darwinbox.in:443/ms/candidate/careers",
    ],
)
def test_a_not_read_host_in_another_spelling_is_never_requested(
    fake_site: FakeSite, make_client: MakeClient, spelling: str
) -> None:
    fake_site.add(PAGE, httpx.Response(302, headers=[(b"location", spelling.encode())]))
    with pytest.raises(FetchError):  # httpx itself refuses some spellings: "network"
        make_client().get(PAGE)
    assert not_read_calls(fake_site) == []


def test_robots_txt_redirecting_onto_workday_stops_the_read(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """The real run: robots.txt of the careers host redirected onto Workday and was fetched."""
    workday_robots = "https://acmeanalytics.wd5.myworkdayjobs.com/robots.txt"
    fake_site.add(ROBOTS, status_code=301, headers={"location": workday_robots})
    client = make_client()
    error = not_read_error(client, PAGE)
    assert (error.kind, error.system, error.url) == ("not_read_system", "workday", PAGE)
    again = not_read_error(client, f"{ACME}/jobs/2")  # kept for the run: robots.txt not asked again
    assert again.url == f"{ACME}/jobs/2"
    assert fake_site.urls() == [ROBOTS]
    assert client.stats()["robots_fetches"] == 1


def test_robots_txt_redirecting_twice_onto_keka_stops_the_read(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    www_robots = "https://www.acme-analytics.example/robots.txt"
    fake_site.add(ROBOTS, status_code=301, headers={"location": www_robots})
    fake_site.add(
        www_robots, status_code=302, headers={"location": "https://acmeanalytics.keka.com/r.txt"}
    )
    error = not_read_error(make_client(), PAGE)
    assert (error.system, error.url) == ("keka", PAGE)
    assert fake_site.urls() == [ROBOTS, www_robots]


def test_robots_txt_onto_a_not_read_system_is_not_kept_on_disk(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, status_code=302, headers={"location": f"{WORKDAY}/robots.txt"})
    cache = tmp_path / "c"
    not_read_error(make_client(cache), PAGE)
    assert not (cache / "robots").exists()
    not_read_error(make_client(cache), PAGE)  # a new run asks robots.txt again, never Workday
    assert fake_site.urls() == [ROBOTS, ROBOTS]


def test_a_cached_page_that_ended_on_workday_is_not_served(
    tmp_path: Path, fake_site: FakeSite, make_client: MakeClient
) -> None:
    """A cache written before this check could hold a page read through a redirect."""
    cache = tmp_path / "c"
    client = make_client(cache)
    entry = http_module._PageEntry(
        url=PAGE,
        final_url=WORKDAY,
        status=200,
        content_type="text/html",
        fetched_at=client._clock.now(),
    )
    client._write_page(entry, b"<html>workday</html>")
    error = not_read_error(client, PAGE)
    assert (error.system, error.url) == ("workday", WORKDAY)
    assert fake_site.urls() == [ROBOTS]  # robots.txt of the careers host only


def test_a_not_read_error_and_its_log_hold_no_link(
    fake_site: FakeSite, make_client: MakeClient, caplog: pytest.LogCaptureFixture
) -> None:
    secret = f"{WORKDAY}/job/Pune/Data-Engineer_R-7731?source=tok-123"
    fake_site.add(PAGE, status_code=302, headers={"location": secret})
    with caplog.at_level(logging.DEBUG, logger="jobhunter.sources"):
        error = not_read_error(make_client(), PAGE)
    assert error.url == secret
    assert str(error) == "not_read_system"
    assert "not_read_system" in caplog.text
    for part in ("tok-123", "R-7731", "External_Careers", "/jobs"):
        assert part not in caplog.text


def test_a_not_read_system_after_a_denied_check_stays_denied(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """The built-in denylist is checked first: a denied portal is never a not-read system."""
    fake_site.add(PAGE, status_code=302, headers={"location": "https://in.indeed.com/cmp/acme"})
    assert fetch_error(make_client(), PAGE).kind == "denied_domain"


def test_hosted_systems_we_read_are_still_followed(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """A careers page's redirect onto a hosted job page (Teamtailor, Workable and the like) is
    followed like any page; only the feed adapters read those systems' feeds (ADR-012 point 8)."""
    target = "https://acmeanalytics.teamtailor.com/jobs"
    fake_site.add(PAGE, status_code=302, headers={"location": target})
    fake_site.add(target, text="jobs")
    assert make_client().get(PAGE).url == target


# ---------------------------------------------------------------- hosts that are not IDNA names

BAD_IDNA_HOSTS = [
    "xn--a-.example",  # an A-label may not end with a hyphen
    "XN--A-.example",
    "xn--.example",  # an empty A-label
    "xn--zz.example",  # not valid Punycode
    "jobs.xn--zz.acme.example",  # a bad label that is not the first one
    "careers.xn--a-.example",
    "xn--ls8h.example",  # decodes to an emoji, which IDNA 2008 refuses
    "acmeanalytics.wd3.myworkdayjobs%2Ecom",  # no escapes in a host name
    "acmeanalytics.wd3.myworkdayjobs.com%00.acme.example",
]
LONG_LABEL_HOST = "a" * 64 + ".example"  # a label longer than 63: refused by url_host


@pytest.mark.parametrize("host", [*BAD_IDNA_HOSTS, LONG_LABEL_HOST])
def test_a_host_that_is_not_an_idna_name_is_bad_url(
    fake_site: FakeSite, make_client: MakeClient, host: str
) -> None:
    client = make_client()
    error = fetch_error(client, f"https://{host}/jobs/1")
    assert error.kind == "bad_url"
    assert fake_site.urls() == []
    assert client.stats()["bad_url"] == 1


@pytest.mark.parametrize("host", [*BAD_IDNA_HOSTS, LONG_LABEL_HOST])
def test_a_redirect_onto_a_host_that_is_not_an_idna_name_is_bad_url(
    fake_site: FakeSite, make_client: MakeClient, host: str
) -> None:
    fake_site.add(PAGE, status_code=302, headers={"location": f"https://{host}/jobs/1"})
    assert fetch_error(make_client(), PAGE).kind == "bad_url"
    assert fake_site.urls() == [ROBOTS, PAGE]


@pytest.mark.parametrize("host", BAD_IDNA_HOSTS)
def test_as_sent_refuses_a_host_that_is_not_an_idna_name(host: str) -> None:
    with pytest.raises(FetchError) as caught:
        http_module._as_sent(f"https://{host}/jobs/1")
    assert caught.value.kind == "bad_url"


@pytest.mark.parametrize(
    "host",
    [
        "xn--mller-kva.example",
        "müller.example",
        "careers.xn--fiqs8s.example",
        "a_b.example",
        "careers.acme.example.",
        "93.184.216.34",
        "[2606:2800:220:1::1]",
        "[2606:ABCD::1]:8443",
    ],
)
def test_a_valid_idna_or_plain_host_is_read(
    fake_site: FakeSite, make_client: MakeClient, host: str
) -> None:
    assert make_client().get(f"https://{host}/jobs").status == 200


@pytest.mark.parametrize("error", [UnicodeError("label"), ValueError("cannot encode")])
def test_a_value_error_raised_while_sending_is_bad_url(
    fake_site: FakeSite, make_client: MakeClient, error: ValueError
) -> None:
    """Nothing but a FetchError leaves the client, also when httpx cannot encode something."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise error

    fake_site.add(PAGE, refuse)
    assert fetch_error(make_client(), PAGE).kind == "bad_url"
    assert fake_site.urls() == [ROBOTS, PAGE]  # not retried


# ---------------------------------------------------------------- feed size (ADR-012 8)

TEN_MB = b"x" * (10 * 1024 * 1024)
GREENHOUSE_FEED = "https://boards-api.greenhouse.io/v1/boards/acmeanalytics/jobs?content=true"


def test_a_10_mb_greenhouse_feed_is_read(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(GREENHOUSE_FEED, content=TEN_MB, headers={"content-type": "application/json"})
    assert len(make_client().get(GREENHOUSE_FEED).body) == len(TEN_MB)


def test_a_10_mb_careers_page_is_too_large(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(PAGE, content=TEN_MB)
    assert fetch_error(make_client(), PAGE).kind == "too_large"


# One sample feed URL per official feed address (sources/adapters.py is_feed_url, design 3.4).
SAMPLE_FEEDS = [
    "https://boards-api.greenhouse.io/v1/boards/acmeanalytics/jobs",
    "https://api.lever.co/v0/postings/acmeanalytics",
    "https://api.eu.lever.co/v0/postings/acmeanalytics",
    "https://api.ashbyhq.com/posting-api/job-board/acmeanalytics",
    "https://kestrel.pinpointhq.com/postings.json",
    "https://kestrel.teamtailor.com/jobs.rss",
    "https://www.workable.com/api/accounts/kestrel",
    "https://apply.workable.com/api/v1/widget/accounts/kestrel",
]


@pytest.mark.parametrize("feed", SAMPLE_FEEDS)
def test_every_feed_address_uses_the_feed_limit(
    fake_site: FakeSite, make_client: MakeClient, feed: str
) -> None:
    fake_site.add(feed, content=b"f" * (3 * 1024 * 1024))
    client = make_client(max_response_mb=1, max_feed_mb=4)
    assert len(client.get(feed).body) == 3 * 1024 * 1024


@pytest.mark.parametrize("feed", SAMPLE_FEEDS)
def test_a_feed_above_the_feed_limit_is_too_large(
    fake_site: FakeSite, make_client: MakeClient, feed: str
) -> None:
    declared = f"{feed}?declared=1"

    def streamed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=iter([b"f" * (1024 * 1024)] * 3))

    fake_site.add(feed, streamed)
    fake_site.add(declared, content=b"f" * (2 * 1024 * 1024 + 1))
    client = make_client(max_response_mb=1, max_feed_mb=2)
    assert fetch_error(client, feed).kind == "too_large"
    assert fetch_error(client, declared).kind == "too_large"


@pytest.mark.parametrize(
    "url",
    [
        "https://boards.greenhouse.io/acmeanalytics",  # the board page, not the feed API
        "https://job-boards.greenhouse.io/acmeanalytics",
        "https://jobs.lever.co/acmeanalytics",
        "https://jobs.ashbyhq.com/acmeanalytics",
        "https://boards-api.greenhouse.io.acme.example/v1/boards/x/jobs",
        "https://api.lever.co.acme.example/v0/postings/x",
        "https://evil-api.ashbyhq.com/posting-api/job-board/x",
        "https://kestrel.pinpointhq.com/postings/7",  # a job page of the board, not the feed
        "https://kestrel.pinpointhq.com.acme.example/postings.json",
        "https://kestrel.teamtailor.com/jobs",
        "https://www.kestrel.example/jobs.rss",  # a careers-page hop to some site's /jobs.rss
        "https://www.workable.com/",  # Workable's own pages
        "https://www.workable.com/api/accounts/",
        "https://apply.workable.com/kestrel/",
    ],
)
def test_every_other_host_keeps_the_page_limit(
    fake_site: FakeSite, make_client: MakeClient, url: str
) -> None:
    fake_site.add(url, content=b"p" * (2 * 1024 * 1024))
    assert fetch_error(make_client(max_response_mb=1, max_feed_mb=4), url).kind == "too_large"


def test_the_limit_follows_the_host_that_answers(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """A redirect onto a feed host gets the feed limit; one off it gets the page limit."""
    feed = "https://API.Lever.co/v0/postings/acmeanalytics?mode=json"
    sent = "https://api.lever.co/v0/postings/acmeanalytics?mode=json"
    fake_site.add(PAGE, status_code=302, headers={"location": feed})
    fake_site.add(sent, content=b"f" * (3 * 1024 * 1024))
    fake_site.add(f"{ACME}/old-feed", status_code=301, headers={"location": PAGE + "/big"})
    fake_site.add(PAGE + "/big", content=b"p" * (3 * 1024 * 1024))
    client = make_client(max_response_mb=1, max_feed_mb=4)
    assert client.get(PAGE).url == sent
    assert fetch_error(client, f"{ACME}/old-feed").kind == "too_large"


CUSTOM_FEED = "https://jobs.kestrel.example/jobs.rss"  # a Teamtailor custom domain (design 3.2)
CUSTOM_ROBOTS = "https://jobs.kestrel.example/robots.txt"


def on_custom_feed(url: str) -> bool:
    return url.split("?")[0] == CUSTOM_FEED


def test_a_feed_read_gets_the_feed_limit_on_an_address_its_stay_allows(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """Design 2.2 E: the limit is by caller, host and path. A custom-domain /jobs.rss is not an
    official feed host, but the Teamtailor read that passes its stay gets the feed limit."""
    asked: list[str] = []

    def stay(url: str) -> bool:
        asked.append(url)
        return on_custom_feed(url)

    fake_site.add(CUSTOM_FEED, content=b"f" * (3 * 1024 * 1024))
    client = make_client(max_response_mb=1, max_feed_mb=4)
    got = client.get(CUSTOM_FEED, accept="application/rss+xml", stay=stay)
    assert len(got.body) == 3 * 1024 * 1024
    # stay is asked once per hop, before the hop, never again for the size limit: the feed
    # finder's stay counts its request cap (HttpGetter.get, H11d).
    assert asked == [CUSTOM_FEED]


def test_a_careers_page_hop_to_a_jobs_rss_keeps_the_page_limit(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """AC 14: the same /jobs.rss reached by a careers page (no stay) is a page."""
    fake_site.add(PAGE, status_code=302, headers={"location": CUSTOM_FEED})
    fake_site.add(CUSTOM_FEED, content=b"f" * (3 * 1024 * 1024))
    client = make_client(max_response_mb=1, max_feed_mb=4)
    assert fetch_error(client, PAGE).kind == "too_large"
    assert fetch_error(client, CUSTOM_FEED).kind == "too_large"


def test_robots_txt_of_a_feed_read_keeps_the_page_limit(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """robots.txt of a feed read is not part of the feed: above the page limit it is not read,
    so the feed host is skipped and the feed itself is never requested."""
    fake_site.add(CUSTOM_ROBOTS, content=b"User-agent: *\nAllow: /\n" + b"#" * (2 * 1024 * 1024))
    fake_site.add(CUSTOM_FEED, content=b"f")
    client = make_client(max_response_mb=1, max_feed_mb=4)
    with pytest.raises(FetchError) as caught:
        client.get(CUSTOM_FEED, stay=on_custom_feed)
    assert caught.value.kind == "robots_unreachable"
    assert fake_site.urls() == [CUSTOM_ROBOTS]


# ---------------------------------------------------------------- stay (feed reads)
# ADR-012 point 8 "A feed never leaves its own address", design 2.2 A2. Made-up board: Kestrel Labs.

FEED = "https://kestrel.pinpointhq.com/postings.json"
FEED_ROBOTS = "https://kestrel.pinpointhq.com/robots.txt"
MARKETING = "https://www.pinpointhq.com/"


def on_feed(url: str) -> bool:
    """A test stay: only the Kestrel feed address itself."""
    return url == FEED


class ResolveSpy:
    """Fake DNS that records every host it is asked for (all public)."""

    def __init__(self) -> None:
        self.hosts: list[str] = []

    def __call__(self, host: str) -> list[str]:
        self.hosts.append(host)
        return [PUBLIC_IP]


def off_feed_error(client: PoliteClient, url: str, stay: Callable[[str], bool]) -> OffFeedRedirect:
    with pytest.raises(OffFeedRedirect) as caught:
        client.get(url, accept="application/json", stay=stay)
    return caught.value


def test_a_hop_off_the_feed_is_refused_before_dns_robots_and_the_request(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """The refused hop is never resolved, its robots.txt is never read, it is never requested."""
    fake_site.add(FEED, status_code=302, headers={"location": MARKETING})
    spy = ResolveSpy()
    client = make_client(resolve=spy)
    error = off_feed_error(client, FEED, on_feed)
    assert (error.kind, error.status, error.host) == ("board_not_found", None, "www.pinpointhq.com")
    assert fake_site.urls() == [FEED_ROBOTS, FEED]
    assert "www.pinpointhq.com" not in spy.hosts
    assert client.stats()["board_not_found"] == 1


def test_the_first_url_is_checked_too(fake_site: FakeSite, make_client: MakeClient) -> None:
    spy = ResolveSpy()
    error = off_feed_error(make_client(resolve=spy), MARKETING, on_feed)
    assert error.host == "www.pinpointhq.com"
    assert fake_site.urls() == []
    assert spy.hosts == []


def test_stay_is_asked_for_every_hop_in_order(fake_site: FakeSite, make_client: MakeClient) -> None:
    widget = "https://apply.workable.com/api/v1/widget/accounts/kestrel?details=true"
    first = "https://www.workable.com/api/accounts/kestrel?details=true"
    fake_site.add(first, status_code=302, headers={"location": widget})
    fake_site.add(widget, text='{"jobs": []}')
    asked: list[str] = []

    def stay(url: str) -> bool:
        asked.append(url)
        return url in (first, widget)

    result = make_client().get(first, accept="application/json", stay=stay)
    assert (result.url, result.body) == (widget, b'{"jobs": []}')
    assert asked == [first, widget]
    assert fake_site.urls() == [
        "https://www.workable.com/robots.txt",
        first,
        "https://apply.workable.com/robots.txt",
        widget,
    ]


def test_without_stay_the_same_redirect_is_followed(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """stay=None keeps today's behaviour (careers pages, Greenhouse, Lever, Ashby)."""
    fake_site.add(FEED, status_code=302, headers={"location": MARKETING})
    assert make_client().get(FEED).url == MARKETING
    assert fake_site.urls() == [
        FEED_ROBOTS,
        FEED,
        "https://www.pinpointhq.com/robots.txt",
        MARKETING,
    ]


def test_a_hop_onto_a_not_read_system_still_names_the_system(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """Acceptance 11: a redirect from a feed to Workday gives not_read_system, never requested."""
    fake_site.add(FEED, status_code=302, headers={"location": WORKDAY})
    with pytest.raises(NotReadSystemError) as caught:
        make_client().get(FEED, stay=on_feed)
    assert (caught.value.kind, caught.value.system, caught.value.url) == (
        "not_read_system",
        "workday",
        WORKDAY,
    )
    assert fake_site.urls() == [FEED_ROBOTS, FEED]


def test_a_cached_page_that_left_the_feed_is_refused(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """A read without stay may have cached a redirect off the feed; a feed read never uses it."""
    fake_site.add(FEED, status_code=302, headers={"location": MARKETING})
    client = make_client()
    client.get(FEED)
    before = len(fake_site.calls)
    assert off_feed_error(client, FEED, on_feed).host == "www.pinpointhq.com"
    assert len(fake_site.calls) == before


def test_a_cached_feed_answer_is_used_with_stay(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(FEED, text='{"data": []}')
    client = make_client()
    client.get(FEED, stay=on_feed)
    again = client.get(FEED, stay=on_feed)
    assert (again.from_cache, again.body) == (True, b'{"data": []}')
    assert fake_site.urls() == [FEED_ROBOTS, FEED]


def test_the_refusal_and_its_log_hold_no_link(
    fake_site: FakeSite, make_client: MakeClient, caplog: pytest.LogCaptureFixture
) -> None:
    fake_site.add(FEED, status_code=302, headers={"location": MARKETING + "secret?q=1"})
    with caplog.at_level(logging.DEBUG, logger="jobhunter.sources.http"):
        error = off_feed_error(make_client(), FEED, on_feed)
    assert str(error) == "board_not_found"
    assert caplog.messages
    assert all("secret" not in m and "http" not in m for m in caplog.messages)
