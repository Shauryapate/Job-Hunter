"""sources/domains.py: registrable domain, canonical URL, public-host check."""

from __future__ import annotations

import socket
from typing import Any
from urllib.parse import urlsplit

import pytest

from jobhunter.sources import domains
from jobhunter.sources.base import FetchError, clean_text
from jobhunter.sources.domains import (
    canonical_url,
    check_public_url,
    registrable_domain,
    system_resolve,
    url_host,
)
from tests.sources.conftest import PUBLIC_IP, public_resolve
from tests.sources.test_base import BAD_LINKS, raw_job


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("boards-api.greenhouse.io", "greenhouse.io"),
        ("job-boards.greenhouse.io", "greenhouse.io"),
        ("a.b.example.com", "example.com"),
        ("example.com", "example.com"),
        ("x.co.in", "x.co.in"),
        ("careers.acme.co.in", "acme.co.in"),
        ("www.acme.com.au", "acme.com.au"),
        ("jobs.acme.org.uk", "acme.org.uk"),
        ("acme.firm.in", "acme.firm.in"),
        ("api.eu.lever.co", "lever.co"),  # "eu" is not a second-level label
        ("x.co.india", "co.india"),  # the last label must have two letters
        ("WWW.Example.COM.", "example.com"),
        ("localhost", "localhost"),
        ("93.184.216.34", "93.184.216.34"),
        ("2001:db8::1", "2001:db8::1"),
    ],
)
def test_registrable_domain(host: str, expected: str) -> None:
    assert registrable_domain(host) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("HTTPS://Jobs.Acme.COM/Open/Role/", "https://jobs.acme.com/Open/Role"),
        ("https://acme.com/", "https://acme.com"),
        ("https://acme.com", "https://acme.com"),
        ("https://acme.com/jobs#apply", "https://acme.com/jobs"),
        ("https://acme.com/jobs?b=2&a=1", "https://acme.com/jobs?a=1&b=2"),
        ("https://acme.com/jobs?", "https://acme.com/jobs"),
        (
            "https://acme.com/jobs?utm_source=x&UTM_Medium=y&gclid=1&fbclid=2&id=7",
            "https://acme.com/jobs?id=7",
        ),
        ("https://acme.com/j?gh_jid=123&gh_src=abc", "https://acme.com/j?gh_jid=123"),
        ("https://acme.com/j?ashby_jid=9&lever-source=x", "https://acme.com/j?ashby_jid=9"),
        ("https://acme.com:443/a", "https://acme.com/a"),
        ("http://acme.com:80/a", "http://acme.com/a"),
        ("https://acme.com:8443/a", "https://acme.com:8443/a"),
        ("https://user:pw@acme.com/a", "https://acme.com/a"),
        ("https://acme.com/a?x=", "https://acme.com/a?x="),
        ("https://[2001:db8::1]/a/", "https://[2001:db8::1]/a"),
        ("  https://acme.com/a  ", "https://acme.com/a"),
        ("mailto:asha@example.com", "mailto:asha@example.com"),
        ("not a url", "not a url"),
        ("https://acme.com:99999/a", "https://acme.com:99999/a"),
    ],
)
def test_canonical_url(url: str, expected: str) -> None:
    assert canonical_url(url) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://acme.example/jobs?x=\ud800", "https://acme.example/jobs?x="),
        ("https://acme.example/jobs?x=\udc80&b=2&a=1", "https://acme.example/jobs?a=1&b=2&x="),
        ("https://acme.example/jobs/\ud83d", "https://acme.example/jobs"),
        ("https://ac\ud800me.example/jobs/1", "https://acme.example/jobs/1"),
        ("https://acme.example/jobs/1?\x00ref=\x1bli", "https://acme.example/jobs/1?ref=li"),
        ("/jobs/\ud800?q=\udfff", "/jobs/?q="),
        ("mailto:asha\ud800@acme.example", "mailto:asha@acme.example"),
    ],
)
def test_canonical_url_cleans_the_link_first_so_it_never_fails_to_encode(
    url: str, expected: str
) -> None:
    """QC B3: a lone surrogate in a query made urlencode raise UnicodeEncodeError, so a careers
    page failed as internal and manual add answered 500. The key is the key of the link as
    RawJob cleans it (clean_text), so a stored link and a re-read link get one key."""
    assert canonical_url(url) == expected
    assert canonical_url(url) == canonical_url(clean_text(url))


@pytest.mark.parametrize("url", BAD_LINKS)
def test_canonical_url_of_an_unreadable_link_is_only_a_key_never_an_admission(url: str) -> None:
    """canonical_url never raises (careers pages call it on every href) and gives a text that
    urlsplit cannot read back unchanged, but the link itself is still refused by RawJob."""
    key = canonical_url(url)
    try:
        urlsplit(url).port  # noqa: B018
    except ValueError:
        assert key == url
    with pytest.raises(ValueError, match="absolute http or https URL"):
        raw_job(url=url)


def test_canonical_url_is_stable() -> None:
    once = canonical_url("https://Acme.com/Jobs/?z=1&utm_campaign=x&a=2#top")
    assert canonical_url(once) == once


@pytest.mark.parametrize(
    "url",
    [
        "ftp://acme.com/file",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "acme.com/jobs",
        "https://",
        "https:///path",
        "https://user:pw@acme.com/",
        "https://user@acme.com/",
        "https://acme.com:notaport/",
        "https://acme.com:99999/",
        "https://ac me.com/",
        "",
    ],
)
def test_url_host_refuses_bad_urls(url: str) -> None:
    with pytest.raises(FetchError) as caught:
        url_host(url)
    assert caught.value.kind == "bad_url"


def test_url_host_normalises() -> None:
    assert url_host("HTTPS://Jobs.Acme.COM./x") == "jobs.acme.com"
    assert url_host("https://bücher.example/x") == "xn--bcher-kva.example"
    assert url_host("http://[2001:db8::1]:8080/") == "2001:db8::1"


def test_url_host_refuses_host_that_idna_cannot_encode() -> None:
    with pytest.raises(FetchError) as caught:
        url_host("https://" + "a" * 70 + ".example/")
    assert caught.value.kind == "bad_url"


@pytest.mark.parametrize(
    "url",
    [
        "https://xn--a-.example/jobs/1",  # an A-label must not end with a hyphen
        "https://jobs.xn--abc-.example/",
        "https://xn--.example/",  # no Punycode at all
        "https://careers.xn--zz-\u00e9.example/",
        "https://ac\ud800me.example/jobs/1",  # a lone surrogate cannot be encoded
    ],
)
def test_url_host_refuses_a_host_that_is_not_a_valid_idna_name(url: str) -> None:
    """QC B3 (IDNA): httpx decodes every A-label and raised a raw idna.IDNAError (500 in manual
    add). ADR-012 point 8: such a host is refused before any request."""
    with pytest.raises(FetchError) as caught:
        url_host(url)
    assert caught.value.kind == "bad_url"


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://xn--mnchen-3ya.example/jobs", "xn--mnchen-3ya.example"),
        ("https://jobs.xn--bcher-kva.example/", "jobs.xn--bcher-kva.example"),
        ("https://careers.acme-data.example/", "careers.acme-data.example"),
        ("https://my_team.acme.example/", "my_team.acme.example"),
    ],
)
def test_url_host_keeps_a_valid_a_label_and_plain_hosts(url: str, host: str) -> None:
    assert url_host(url) == host


def test_check_public_url_returns_host() -> None:
    assert check_public_url("https://jobs.acme.com/x", public_resolve) == "jobs.acme.com"
    assert check_public_url(f"http://{PUBLIC_IP}/", public_resolve) == PUBLIC_IP


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://LOCALHOST./",
        "http://api.localhost/",
        "http://printer.local/",
        "http://db.internal/",
        "http://intranet/",
        "http://127.0.0.1/",
        "http://127.1.2.3:8100/",
        "http://10.0.0.5/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data",
        "http://100.64.0.1/",
        "http://0.0.0.0/",
        "http://224.0.0.1/",
        "http://240.0.0.1/",
        "http://[::1]/",
        "http://[fe80::1]/",
        "http://[fc00::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:10.0.0.1]/",
        "http://[2002:7f00:1::]/",  # 6to4 of 127.0.0.1
    ],
)
def test_check_public_url_refuses_local_and_private_hosts(url: str) -> None:
    with pytest.raises(FetchError) as caught:
        check_public_url(url, public_resolve)
    assert caught.value.kind == "not_public_host"


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["10.1.2.3"],
        [PUBLIC_IP, "192.168.0.10"],  # one private answer is enough to refuse
        ["::1"],
        ["fe80::1%eth0"],
        ["not-an-ip"],
    ],
)
def test_check_public_url_refuses_private_dns_answers(addresses: list[str]) -> None:
    with pytest.raises(FetchError) as caught:
        check_public_url("https://rebind.example.com/", lambda host: addresses)
    assert caught.value.kind == "not_public_host"


def test_check_public_url_dns_failure_is_network() -> None:
    def fail(host: str) -> list[str]:
        raise socket.gaierror("no such host")

    with pytest.raises(FetchError) as caught:
        check_public_url("https://gone.example.com/", fail)
    assert caught.value.kind == "network"
    with pytest.raises(FetchError) as caught:
        check_public_url("https://empty.example.com/", lambda host: [])
    assert caught.value.kind == "network"


def test_check_public_url_bad_url_before_dns() -> None:
    asked: list[str] = []

    def resolve(host: str) -> list[str]:
        asked.append(host)
        return [PUBLIC_IP]

    with pytest.raises(FetchError) as caught:
        check_public_url("ftp://acme.com/", resolve)
    assert caught.value.kind == "bad_url"
    assert asked == []


def test_check_public_url_ip_literal_needs_no_dns() -> None:
    def resolve(host: str) -> list[str]:
        raise AssertionError("DNS must not be asked for an IP literal")

    assert check_public_url(f"https://{PUBLIC_IP}/", resolve) == PUBLIC_IP


def test_system_resolve_uses_getaddrinfo(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(host: str, port: Any, **kwargs: Any) -> list[Any]:
        assert host == "acme.example"
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_IP, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_IP, 0)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:2800:220:1::1", 0, 0, 0)),
        ]

    monkeypatch.setattr(domains.socket, "getaddrinfo", fake_getaddrinfo)
    assert system_resolve("acme.example") == sorted([PUBLIC_IP, "2606:2800:220:1::1"])
