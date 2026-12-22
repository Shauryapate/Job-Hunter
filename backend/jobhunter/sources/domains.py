"""Host names and URLs: registrable domain, canonical URL for duplicates, public-host check.

ARCHITECTURE section 12.2 and ADR-012 (rule 7: only public hosts, also after DNS).
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from typing import Final
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from jobhunter.sources.base import FetchError, clean_text

# The second-last label that makes a three-label registrable domain ("x.co.in", "x.com.au").
_SECOND_LEVEL: Final[frozenset[str]] = frozenset(
    {"co", "com", "net", "org", "gov", "ac", "edu", "res", "gen", "firm", "ind"}
)

# Query parameters that only track where a click came from. Kept small on purpose: dropping a
# parameter that tells two jobs apart would merge them (gh_jid and ashby_jid are kept).
_TRACKING_PARAMS: Final[frozenset[str]] = frozenset(
    {
        "gclid",
        "fbclid",
        "msclkid",
        "dclid",
        "yclid",
        "igshid",
        "mc_cid",
        "mc_eid",
        "_hsenc",
        "_hsmi",
        "gh_src",
        "lever-source",
        "lever-origin",
    }
)
_DEFAULT_PORTS: Final[dict[str, int]] = {"http": 80, "https": 443}

# Host names that are never public, whatever DNS says.
_LOCAL_SUFFIXES: Final[tuple[str, ...]] = (".localhost", ".local", ".internal", ".lan", ".home")


def normalise_host(host: str) -> str:
    """Lower case, no trailing dot."""
    return host.strip().lower().rstrip(".")


def registrable_domain(host: str) -> str:
    """The part of a host name that one owner controls.

    The last two labels, or the last three when the second-last label is a common second-level
    label and the last label has two letters: "boards-api.greenhouse.io" -> "greenhouse.io",
    "x.co.in" -> "x.co.in". An IP address is its own domain.
    """
    name = normalise_host(host)
    if _ip_or_none(name) is not None:
        return name
    labels = [label for label in name.split(".") if label]
    if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def canonical_url(url: str) -> str:
    """The URL in one stable spelling, for duplicate checks.

    Lower-case scheme and host, no default port, no user info, no fragment, no tracking
    parameters, sorted query, no trailing slash. The text is cleaned first (clean_text, as RawJob
    cleans a link), so the key never fails to encode. Anything that is not an http(s) URL, or
    that urlsplit cannot read, comes back cleaned and stripped but otherwise unchanged. The result
    is only a key to compare links; it never admits a link: RawJob (sources/base.is_http_url)
    refuses such links before anything is stored, and url_host refuses them before any request.
    """
    text = clean_text(url).strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return text
    scheme = parts.scheme.lower()
    host = normalise_host(parts.hostname or "")
    if scheme not in _DEFAULT_PORTS or not host:
        return text
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    netloc = host if port is None or port == _DEFAULT_PORTS[scheme] else f"{host}:{port}"
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking(key)
    )
    path = parts.path.rstrip("/")
    return urlunsplit((scheme, netloc, path, urlencode(query), ""))


def _is_tracking(key: str) -> bool:
    lowered = key.lower()
    return lowered.startswith("utm_") or lowered in _TRACKING_PARAMS


def url_host(url: str) -> str:
    """The normalised host of an absolute http(s) URL. Raises FetchError("bad_url").

    URLs with user info ("user:pass@host") are refused: they would turn into an auth header.
    A host that is not a valid IDNA name (an A-label such as "xn--a-" that does not decode) is
    refused too, before any request (ADR-012 point 8).
    """
    try:
        parts = urlsplit(url.strip())
        parts.port  # noqa: B018  (raises ValueError for a bad port)
    except ValueError:
        raise FetchError("bad_url") from None
    if parts.scheme.lower() not in _DEFAULT_PORTS:
        raise FetchError("bad_url")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise FetchError("bad_url")
    host = normalise_host(parts.hostname or "")
    if not host or any(char.isspace() for char in host):
        raise FetchError("bad_url")
    if _ip_or_none(host) is None:
        try:
            host = host.encode("idna").decode("ascii")
            host.encode("ascii").decode("idna")  # an A-label must decode
        except UnicodeError:
            raise FetchError("bad_url") from None
    return host


def system_resolve(host: str) -> list[str]:
    """Every IP address that DNS gives for host. Raises OSError when DNS fails."""
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({str(info[4][0]) for info in infos})


def check_public_url(url: str, resolve: Callable[[str], list[str]] = system_resolve) -> str:
    """Return the host of url when it is an http(s) URL of a public host.

    Raises FetchError("bad_url") for anything else that is not a valid absolute http(s) URL,
    FetchError("not_public_host") for localhost, single-label names and private, loopback,
    link-local, reserved or multicast addresses (also when DNS gives one of them), and
    FetchError("network") when DNS gives no answer.
    """
    host = url_host(url)
    literal = _ip_or_none(host)
    if literal is not None:
        if not _is_public_ip(literal):
            raise FetchError("not_public_host")
        return host
    if host == "localhost" or host.endswith(_LOCAL_SUFFIXES) or "." not in host:
        raise FetchError("not_public_host")
    try:
        addresses = resolve(host)
    except OSError:
        raise FetchError("network") from None
    if not addresses:
        raise FetchError("network")
    for address in addresses:
        ip = _ip_or_none(address.split("%", 1)[0])
        if ip is None or not _is_public_ip(ip):
            raise FetchError("not_public_host")
    return host


def _ip_or_none(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    candidate = text[1:-1] if text.startswith("[") and text.endswith("]") else text
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        return None


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if mapped is not None:
            return _is_public_ip(mapped)
    return ip.is_global and not ip.is_multicast
