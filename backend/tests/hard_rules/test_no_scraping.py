"""Hard rule 3: no scraping of sites that need a login or forbid automated access.

The polite client refuses every denied portal (and its subdomains) before any request, also when
a redirect leads there. Config can add domains, never remove one. Only sources/http.py may open
network connections in sources/ and pipeline/ (ADR-012 point 1: one network door).
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
import respx
from pydantic import ValidationError

from jobhunter.pipeline.config import HttpConfig
from jobhunter.sources.base import FetchError
from jobhunter.sources.denylist import DENIED_BRANDS, DENIED_DOMAINS
from jobhunter.sources.domains import registrable_domain
from jobhunter.sources.http import PoliteClient
from tests.hard_rules.common import BACKEND_SRC
from tests.sources.conftest import PUBLIC_IP, FakeClock, http_config
from tests.sources.test_denylist import brand_only_hosts, config_entries, extras_for

NETWORK_DOOR = BACKEND_SRC / "sources" / "http.py"
SCANNED_DIRS = (BACKEND_SRC / "sources", BACKEND_SRC / "pipeline")
# Modules that open network connections. Only the network door may import them.
NETWORK_MODULES = (
    "httpx",
    "httpcore",
    "requests",
    "urllib3",
    "urllib.request",
    "http.client",
    "aiohttp",
    "pycurl",
    "httplib2",
    "treq",
    "websocket",
    "websockets",
    "ftplib",
)
# The raw socket module: the network door, and domains.py for DNS lookups only.
SOCKET_ALLOWED = (NETWORK_DOOR, BACKEND_SRC / "sources" / "domains.py")

SPEC_EXAMPLES = (
    "https://www.linkedin.com/jobs/view/123",
    "https://in.linkedin.com/company/acme-analytics/jobs",
    "https://in.indeed.com/viewjob?jk=abc",
    "https://indeed.co.in/jobs?q=data",
    "https://www.naukri.com/job-listings-data-scientist-acme",
    "https://www.glassdoor.co.in/Job/index.htm",
    "https://wellfound.com/jobs",
    "https://angel.co/company/acme",
    "http://WWW.LINKEDIN.COM./jobs",
)


class Recorder:
    """A transport and a DNS that record every use, so a test can prove nothing was asked."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.lookups: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        return httpx.Response(200, text="ok")

    def resolve(self, host: str) -> list[str]:
        self.lookups.append(host)
        return [PUBLIC_IP]


def client_for(
    tmp_path: Path,
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
    **config: object,
) -> tuple[PoliteClient, Recorder]:
    """A polite client on a fake clock. Without a handler, the recorder answers 200."""
    recorder = Recorder()
    client = PoliteClient(
        http_config(**config),
        tmp_path / "cache",
        FakeClock(),
        transport=httpx.MockTransport(handler or recorder.handler),
        resolve=recorder.resolve,
    )
    return client, recorder


def kind_of(client: PoliteClient, url: str) -> str:
    with pytest.raises(FetchError) as caught:
        client.get(url)
    return caught.value.kind


def assert_denied(client: PoliteClient, url: str) -> None:
    with pytest.raises(FetchError) as caught:
        client.get(url)
    assert caught.value.kind == "denied_domain"


@pytest.mark.parametrize("url", SPEC_EXAMPLES)
def test_client_refuses_denied_portals_before_any_request(tmp_path: Path, url: str) -> None:
    client, recorder = client_for(tmp_path)
    assert_denied(client, url)
    assert recorder.requests == []
    assert recorder.lookups == []  # refused even before DNS
    client.close()


@pytest.mark.parametrize("domain", sorted(DENIED_DOMAINS))
def test_every_built_in_domain_and_subdomain_is_refused(tmp_path: Path, domain: str) -> None:
    client, recorder = client_for(tmp_path)
    for url in (f"https://{domain}/", f"https://www.{domain}/jobs", f"http://in.{domain}/x"):
        assert_denied(client, url)
    assert recorder.requests == []
    client.close()


@pytest.mark.parametrize(
    "target",
    [
        "https://www.linkedin.com/jobs/view/1",
        "https://in.indeed.com/viewjob?jk=1",
        "https://www.naukri.com/job-1",
        "https://lnkd.in/abc",
    ],
)
def test_redirect_to_a_denied_portal_is_refused(tmp_path: Path, target: str) -> None:
    router = respx.MockRouter(assert_all_called=False)
    start = "https://careers.acme-analytics.example/apply/1"
    router.get("https://careers.acme-analytics.example/robots.txt").respond(404)
    router.get(start).respond(302, headers={"location": target})
    denied = router.route(host=urlsplit(target).hostname)
    client, _ = client_for(tmp_path, router.handler)
    assert_denied(client, start)
    assert not denied.called
    assert [str(call.request.url) for call in router.calls] == [
        "https://careers.acme-analytics.example/robots.txt",
        start,
    ]
    client.close()


def test_redirect_chain_is_checked_at_every_hop(tmp_path: Path) -> None:
    router = respx.MockRouter(assert_all_called=False)
    router.get(url__regex=r".*/robots\.txt$").respond(404)
    router.get("https://jobs.acme-analytics.example/a").respond(
        301, headers={"location": "https://go.globex-hiring.example/b"}
    )
    router.get("https://go.globex-hiring.example/b").respond(
        302, headers={"location": "https://www.linkedin.com/jobs/view/9"}
    )
    client, _ = client_for(tmp_path, router.handler)
    assert_denied(client, "https://jobs.acme-analytics.example/a")
    assert all("linkedin" not in str(call.request.url) for call in router.calls)
    client.close()


class Hops:
    """A start page that redirects onto `target`, with robots.txt answering 404 everywhere."""

    def __init__(self, start: str, target: str, *, robots_redirect: bool = False) -> None:
        self.start = start
        self.target = target
        self.robots_redirect = robots_redirect
        self.requests: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if url == f"{urlsplit(self.start).scheme}://{urlsplit(self.start).netloc}/robots.txt":
            if self.robots_redirect:
                return httpx.Response(301, headers={"location": self.target})
            return httpx.Response(404)
        if url == self.start:
            return httpx.Response(
                200 if self.robots_redirect else 302,
                text="ok",
                headers={} if self.robots_redirect else {"location": self.target},
            )
        return httpx.Response(404)

    def reached(self, host: str) -> list[str]:
        return [url for url in self.requests if urlsplit(url).hostname == host]


FIRST_BRAND_ONLY_HOST = [
    (brand, next(h for b, h in brand_only_hosts() if b == brand)) for brand in sorted(DENIED_BRANDS)
]
START_URL = "https://careers.globex-hiring.example/apply/1"  # not in any extras_for list


@pytest.mark.parametrize(("brand", "host"), FIRST_BRAND_ONLY_HOST)
def test_redirect_to_a_brand_only_host_is_refused_whatever_config_lists(
    tmp_path: Path, brand: str, host: str
) -> None:
    # Only the brand rule refuses this host: a redirect hop must apply it, empty config or not.
    for extra in extras_for(brand, host):
        hops = Hops(START_URL, f"https://{host}/jobs/1")
        client, _ = client_for(tmp_path, hops.handler, extra_denied_domains=extra)
        assert_denied(client, START_URL)
        assert hops.reached(host) == []
        client.close()


@pytest.mark.parametrize(("brand", "host"), FIRST_BRAND_ONLY_HOST)
def test_robots_txt_redirect_to_a_brand_only_host_is_never_followed(
    tmp_path: Path, brand: str, host: str
) -> None:
    for extra in extras_for(brand, host):
        hops = Hops(START_URL, f"https://{host}/robots.txt", robots_redirect=True)
        client, _ = client_for(tmp_path, hops.handler, extra_denied_domains=extra)
        assert kind_of(client, START_URL) == "robots_unreachable"  # nothing to obey: host skipped
        assert hops.reached(host) == []
        client.close()


@pytest.mark.parametrize("robots_redirect", [False, True])
def test_redirect_to_a_domain_only_config_denies_is_refused(
    tmp_path: Path, robots_redirect: bool
) -> None:
    host = "jobs-portal-x.example"
    target = f"https://www.{host}/" + ("robots.txt" if robots_redirect else "list")
    hops = Hops(START_URL, target, robots_redirect=robots_redirect)
    client, _ = client_for(tmp_path, hops.handler, extra_denied_domains=[host])
    if robots_redirect:
        assert kind_of(client, START_URL) == "robots_unreachable"
    else:
        assert_denied(client, START_URL)
    assert hops.reached(f"www.{host}") == []
    client.close()


def test_config_can_add_a_denied_domain(tmp_path: Path) -> None:
    client, recorder = client_for(tmp_path, extra_denied_domains=["jobs-portal-x.example"])
    assert_denied(client, "https://www.jobs-portal-x.example/list")
    client.get("https://careers.acme-analytics.example/jobs")
    assert all("portal-x" not in url for url in recorder.requests)
    client.close()


@pytest.mark.parametrize(
    "extra", [[], ["acme-analytics.example"], ["linkedin.com"], ["linkedin.com", "naukri.com"]]
)
def test_config_cannot_remove_a_built_in_domain(tmp_path: Path, extra: list[str]) -> None:
    client, recorder = client_for(tmp_path, extra_denied_domains=extra)
    for url in SPEC_EXAMPLES:
        assert_denied(client, url)
    assert recorder.requests == []
    client.close()


# Built-in domains that only the domain list protects: no brand rule catches them, so a config
# that could remove one would really let the client through.
NON_BRAND_DOMAINS = sorted(
    d for d in DENIED_DOMAINS if registrable_domain(d).split(".")[0] not in DENIED_BRANDS
)


def test_non_brand_domain_list_is_not_empty() -> None:
    assert NON_BRAND_DOMAINS
    assert {"lnkd.in", "angel.co", "apna.co"} <= set(NON_BRAND_DOMAINS)


@pytest.mark.parametrize("domain", NON_BRAND_DOMAINS)
def test_config_cannot_remove_a_domain_no_brand_covers(tmp_path: Path, domain: str) -> None:
    client, recorder = client_for(tmp_path, extra_denied_domains=[domain])
    for url in (f"https://{domain}/", f"https://www.{domain}/jobs", f"http://in.{domain}/x"):
        assert_denied(client, url)
    assert recorder.requests == []
    assert recorder.lookups == []
    client.close()


@pytest.mark.parametrize(("brand", "host"), brand_only_hosts())
def test_client_refuses_a_brand_only_host_whatever_config_lists(
    tmp_path: Path, brand: str, host: str
) -> None:
    # Only the brand rule protects these hosts: a config list must never switch it off.
    for extra in extras_for(brand, host):
        client, recorder = client_for(tmp_path, extra_denied_domains=extra)
        assert_denied(client, f"https://{host}/jobs")
        assert_denied(client, f"http://{host.upper()}./x")
        assert recorder.requests == []
        assert recorder.lookups == []
        client.close()


@pytest.mark.parametrize("brand", sorted(DENIED_BRANDS))
def test_client_refuses_a_brand_host_with_awkward_config_lists(tmp_path: Path, brand: str) -> None:
    # A brand-label domain, a subdomain, the host itself, two entries, all at once: none of
    # them may switch the rule off, and nothing reaches the network.
    host = next(h for b, h in brand_only_hosts() if b == brand)
    entries = config_entries(host)
    for extra in (entries, entries[-2:], [host, f"{brand}.example"], [f"jobs.{host}", host]):
        client, recorder = client_for(tmp_path, extra_denied_domains=extra)
        assert_denied(client, f"https://{host}/jobs")
        assert recorder.requests == []
        assert recorder.lookups == []
        client.close()


def test_http_config_has_no_way_to_allow_a_domain() -> None:
    denied_fields = {name for name in HttpConfig.model_fields if "domain" in name}
    assert denied_fields == {"extra_denied_domains"}
    for key in ("allowed_domains", "denied_domains", "remove_denied_domains", "allow_domains"):
        with pytest.raises(ValidationError):
            http_config(**{key: ["linkedin.com"]})


def test_manual_add_of_a_denied_link_makes_no_request(tmp_path: Path) -> None:
    manual = pytest.importorskip("jobhunter.sources.manual")
    from jobhunter.pipeline.config import load_sources_config

    client, recorder = client_for(tmp_path)
    with pytest.raises(manual.ManualAddError) as caught:
        manual.raw_job_from_url(
            "https://www.linkedin.com/jobs/view/42", client, load_sources_config(), {}
        )
    assert caught.value.kind == "denied_domain"
    assert recorder.requests == []
    client.close()


# ---------------------------------------------------------------- one network door


def _imported_modules(tree: ast.AST) -> list[str]:
    """Every module a Python file imports, also through __import__ or importlib."""
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
            names += [f"{node.module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Call) and _is_dynamic_import(node.func) and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                names.append(first.value)
    return names


def _is_dynamic_import(func: ast.expr) -> bool:
    if isinstance(func, ast.Name):
        return func.id in ("__import__", "import_module")
    return isinstance(func, ast.Attribute) and func.attr == "import_module"


def _matches(module: str, banned: str) -> bool:
    return module == banned or module.startswith(banned + ".")


def network_imports(
    folders: tuple[Path, ...], door: Path, socket_ok: tuple[Path, ...]
) -> list[str]:
    """'file: module' for every network import outside the door, in every .py file found now."""
    found: list[str] = []
    for folder in folders:
        for path in sorted(folder.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for module in _imported_modules(tree):
                banned = path != door and any(_matches(module, b) for b in NETWORK_MODULES)
                raw_socket = _matches(module, "socket") and path not in socket_ok
                if banned or raw_socket:
                    found.append(f"{path.name}: {module}")
    return found


def test_only_the_network_door_imports_httpx() -> None:
    assert network_imports(SCANNED_DIRS, NETWORK_DOOR, SOCKET_ALLOWED) == []


def test_the_network_door_exists_and_uses_httpx() -> None:
    tree = ast.parse(NETWORK_DOOR.read_text(encoding="utf-8"))
    assert "httpx" in _imported_modules(tree)
    assert all(folder.is_dir() for folder in SCANNED_DIRS)


def test_scanner_finds_new_files_in_any_subfolder(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    (sources / "new_adapter").mkdir(parents=True)
    pipeline = tmp_path / "pipeline"
    pipeline.mkdir()
    door = sources / "http.py"
    door.write_text("import httpx\nimport socket\n")
    (sources / "fine.py").write_text("from urllib.parse import urlsplit\nimport json\n")
    (sources / "new_adapter" / "x.py").write_text("from httpx import Client\n")
    (sources / "y.py").write_text("import requests as r\n")
    (sources / "z.py").write_text("def f():\n    import urllib.request\n")
    (pipeline / "p.py").write_text("import importlib\nimportlib.import_module('httpx')\n")
    (pipeline / "q.py").write_text("__import__('aiohttp')\nfrom http import client\n")
    (pipeline / "s.py").write_text("from socket import create_connection\n")
    found = network_imports((sources, pipeline), door, (door,))
    assert sorted(found) == sorted(
        [
            "y.py: requests",
            "z.py: urllib.request",
            "x.py: httpx",
            "x.py: httpx.Client",
            "p.py: httpx",
            "q.py: aiohttp",
            "q.py: http.client",
            "s.py: socket",
            "s.py: socket.create_connection",
        ]
    )
