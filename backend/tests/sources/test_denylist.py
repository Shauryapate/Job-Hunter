"""sources/denylist.py: built-in denied domains, subdomains, brands and config extras."""

from __future__ import annotations

from itertools import combinations

import pytest

from jobhunter.sources.denylist import DENIED_BRANDS, DENIED_DOMAINS, is_denied
from jobhunter.sources.domains import registrable_domain

ADR_PORTALS = (
    "linkedin.com",
    "naukri.com",
    "indeed.com",
    "indeed.co.in",
    "glassdoor.com",
    "foundit.in",
    "monsterindia.com",
    "instahyre.com",
    "cutshort.io",
    "wellfound.com",
    "angel.co",
    "internshala.com",
    "hirist.com",
    "iimjobs.com",
    "shine.com",
    "timesjobs.com",
    "apna.co",
)


@pytest.mark.parametrize("domain", ADR_PORTALS)
def test_every_adr_portal_is_built_in(domain: str) -> None:
    assert domain in DENIED_DOMAINS


@pytest.mark.parametrize("domain", sorted(DENIED_DOMAINS))
def test_built_in_domain_and_its_subdomains_are_denied(domain: str) -> None:
    assert is_denied(domain)
    assert is_denied(f"www.{domain}")
    assert is_denied(f"in.{domain}")
    assert is_denied(f"a.b.{domain}")


@pytest.mark.parametrize(
    "host",
    [
        "www.linkedin.com",
        "in.linkedin.com",
        "in.indeed.com",
        "indeed.co.in",
        "www.naukri.com",
        "WWW.LinkedIn.COM.",
        " in.Indeed.com ",
        "indeed.co.za",  # brand rule: any country domain of a listed portal
        "uk.indeed.com",
        "glassdoor.de",
        "www.glassdoor.com.au",
        "linkedin.co.uk",
        "naukri.co.in",
    ],
)
def test_denied_hosts(host: str) -> None:
    assert is_denied(host)


@pytest.mark.parametrize(
    "host",
    [
        "boards-api.greenhouse.io",
        "api.lever.co",
        "api.ashbyhq.com",
        "careers.acme-analytics.example",
        "notlinkedin.com",
        "mylinkedin.com",
        "linkedin.com.acme.example",  # a listed name inside another owner's domain
        "linkedincareers.example",
        "indeedly.example",
        "",
        "93.184.216.34",
    ],
)
def test_allowed_hosts(host: str) -> None:
    assert not is_denied(host)


def test_brands_match_their_built_in_domains() -> None:
    for brand in DENIED_BRANDS:
        assert any(registrable_domain(d).split(".")[0] == brand for d in DENIED_DOMAINS), brand


def test_config_extra_domains_add() -> None:
    extra = ["jobs-portal.example", " Other-Portal.EXAMPLE. "]
    assert not is_denied("jobs-portal.example")
    assert is_denied("jobs-portal.example", extra)
    assert is_denied("www.jobs-portal.example", extra)
    assert is_denied("other-portal.example", extra)
    assert not is_denied("acme.example", extra)


def test_config_extra_domains_never_remove() -> None:
    # Whatever the config lists, built-in domains stay denied.
    assert is_denied("www.linkedin.com", [])
    assert is_denied("www.linkedin.com", ["acme.example"])
    assert is_denied("www.linkedin.com", ["linkedin.com"])
    assert is_denied("www.linkedin.com", ["", "  "])


def _not_covered_by_a_brand() -> list[str]:
    """Built-in domains that only the domain list protects (no brand rule catches them)."""
    return sorted(
        d for d in DENIED_DOMAINS if registrable_domain(d).split(".")[0] not in DENIED_BRANDS
    )


def test_some_built_in_domains_are_not_covered_by_a_brand() -> None:
    # Guards the test below: if this list were empty, that test would prove nothing.
    assert _not_covered_by_a_brand()
    assert {"lnkd.in", "angel.co", "apna.co"} <= set(_not_covered_by_a_brand())


@pytest.mark.parametrize("domain", sorted(DENIED_DOMAINS))
def test_listing_a_built_in_domain_in_config_keeps_it_denied(domain: str) -> None:
    assert is_denied(domain, [domain])
    assert is_denied(f"www.{domain}", [domain])


@pytest.mark.parametrize("domain", _not_covered_by_a_brand())
def test_config_cannot_remove_a_domain_no_brand_covers(domain: str) -> None:
    # Listing the domain in config (or its upper-case or dotted form) must not take it away.
    for extra in ([domain], [domain.upper() + "."], [f"www.{domain}"], ["", domain, "  "]):
        for host in (domain, f"www.{domain}", f"in.{domain}", f"a.b.{domain}"):
            assert is_denied(host, extra), (host, extra)


# ------------------------------------------------------- hosts only the brand rule protects

_BRAND_ENDINGS = ("co.za", "de", "com.br", "co.nz", "se", "pl", "com.mx", "co.kr")


def _listed(host: str) -> bool:
    """True when the built-in domain list alone (no brand rule, no config) covers the host."""
    return any(host == d or host.endswith("." + d) for d in DENIED_DOMAINS)


def brand_only_hosts() -> list[tuple[str, str]]:
    """(brand, host) pairs computed from the code: hosts that only the brand rule can refuse.

    For every brand: its name as the first label of the registrable domain, on endings that the
    domain list does not hold, plain and with one or two subdomains.
    """
    pairs: list[tuple[str, str]] = []
    for brand in sorted(DENIED_BRANDS):
        for ending in _BRAND_ENDINGS:
            base = f"{brand}.{ending}"
            if _listed(base):
                continue
            pairs += [(brand, h) for h in (base, f"www.{base}", f"in.jobs.{base}")]
    return pairs


def extras_for(brand: str, host: str) -> list[list[str]]:
    """The config lists that must not switch the brand rule off."""
    own = sorted(d for d in DENIED_DOMAINS if registrable_domain(d).split(".")[0] == brand)
    return [
        [],
        ["acme-analytics.example"],
        own,
        [host],
        [registrable_domain(host)],
        sorted(DENIED_DOMAINS),
    ]


def test_every_brand_has_brand_only_hosts() -> None:
    pairs = brand_only_hosts()
    assert {brand for brand, _ in pairs} == set(DENIED_BRANDS)
    for brand, host in pairs:
        assert not _listed(host), host
        assert registrable_domain(host).split(".")[0] == brand, host
    assert {"linkedin.co.za", "www.glassdoor.de"} <= {host for _, host in pairs}


@pytest.mark.parametrize(("brand", "host"), brand_only_hosts())
def test_brand_only_hosts_are_denied_whatever_config_lists(brand: str, host: str) -> None:
    assert is_denied(host)
    for extra in extras_for(brand, host):
        assert is_denied(host, extra), (host, extra)
        assert is_denied(host.upper() + ".", extra), (host, extra)


# ------------------------------------- the whole matrix: every protected host x every config


def config_entries(host: str) -> list[str]:
    """Realistic and awkward config entries for one host (all valid domain names)."""
    reg = registrable_domain(host)
    brand = reg.split(".")[0]
    own = sorted(d for d in DENIED_DOMAINS if registrable_domain(d).split(".")[0] == brand)
    return [
        "acme-analytics.example",  # unrelated
        *own[:2],  # the brand's own built-in domains
        host,
        f"www.{host}",
        f"jobs.{host}",  # a subdomain of the host
        reg,
        f"jobs.{reg}",  # a subdomain of its registrable domain
        f"{brand}.example",  # the brand label on a domain that is not built in
        f"{brand}.co.zz",
        f"careers.{brand}.example",
    ]


def config_lists(host: str) -> list[list[str]]:
    """[], each entry alone, every pair, all at once, and spelling variants."""
    entries = config_entries(host)
    lists: list[list[str]] = [[], [""], ["", "  "]]
    lists += [[e] for e in entries]
    lists += [list(pair) for pair in combinations(entries, 2)]
    lists += [list(triple) for triple in combinations(entries[:6], 3)]
    lists += [entries, sorted(set(entries) | DENIED_DOMAINS)]
    lists += [[e.upper() + "." for e in entries], [f" {e} " for e in entries]]
    return lists


def protected_hosts() -> list[str]:
    """Every host the code must refuse whatever config says (built-in or brand rule)."""
    hosts = [h for d in sorted(DENIED_DOMAINS) for h in (d, f"www.{d}", f"a.b.{d}")]
    return hosts + [host for _, host in brand_only_hosts()]


def test_matrix_covers_every_host_kind() -> None:
    hosts = protected_hosts()
    assert len(hosts) > 300
    for host in ("lnkd.in", "www.apna.co", "linkedin.co.za", "in.jobs.indeed.com.br"):
        assert host in hosts
    lists = config_lists("linkedin.co.za")
    assert [] in lists
    assert ["linkedin.example"] in lists
    assert ["linkedin.co.za", "linkedin.example"] in lists  # two entries, one is the host
    assert max(map(len, lists)) >= 10


def test_no_config_list_ever_lets_a_protected_host_through() -> None:
    # One rule: config only adds. K1, K3, K2b and the round 1, v11, v12 mutants all break it.
    for host in protected_hosts():
        for extra in config_lists(host):
            assert is_denied(host, extra), (host, extra)
            assert is_denied(host.upper() + ".", extra), (host, extra)


def test_config_extras_never_deny_an_unrelated_host() -> None:
    # The other half: config adds only what it names, so a safe host stays allowed.
    safe = ("api.lever.co", "boards-api.greenhouse.io", "careers.other-firm.example")
    for host in ("linkedin.co.za", "indeed.com", "lnkd.in"):
        for extra in config_lists(host):
            for ok in safe:
                assert not is_denied(ok, extra), (ok, extra)


def test_built_in_list_cannot_be_changed() -> None:
    assert isinstance(DENIED_DOMAINS, frozenset)
    assert isinstance(DENIED_BRANDS, frozenset)
    assert not hasattr(DENIED_DOMAINS, "discard")
