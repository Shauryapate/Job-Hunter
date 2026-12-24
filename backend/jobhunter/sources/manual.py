"""Manual add (source E): read one job the owner pasted. Storing is done by pipeline/store.py.

A link to a denied portal is refused before any request (hard rule 3), and so is a link on a
system we do not read (Workday, SmartRecruiters, Keka, Darwinbox; ADR-012 point 8): the owner
pastes the text instead. A link to one job on a supported board (sources/adapters.py) is read
through that adapter's fetch_one. Any other page is read through JSON-LD, else its title and
visible text.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Mapping
from typing import Final

from bs4 import BeautifulSoup

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.base import (
    AtsKind,
    ErrorKind,
    FeedAdapter,
    FetchError,
    HttpGetter,
    NotReadSystemError,
    RawJob,
    Region,
    is_http_url,
)
from jobhunter.sources.denylist import is_denied
from jobhunter.sources.detect import board_from_job_url, not_read_system
from jobhunter.sources.domains import canonical_url, registrable_domain, url_host
from jobhunter.sources.html_text import main_text
from jobhunter.sources.jsonld import job_postings, posting_to_raw

logger = logging.getLogger(__name__)

MIN_TEXT_CHARS: Final = 200
_MAX_URL_CHARS: Final = 1000
_PLACEHOLDER_HOST: Final = "https://jobhunter.invalid/manual/"  # reserved TLD: never resolves


class ManualAddError(Exception):
    """A pasted job could not be read. ``kind`` is a short error code, never page text.

    ``system`` names the hiring system for the kind not_read_system (workday, keka, ...).
    """

    def __init__(self, kind: ErrorKind, system: str | None = None) -> None:
        super().__init__(kind)
        self.kind: ErrorKind = kind
        self.system = system


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _checked_host(url: str, cfg: SourcesConfig) -> str:
    """The host of a pasted link. Raises ManualAddError for a bad, denied or not-read link.

    A link RawJob would refuse (a control character, a bad port) is bad_url before any request.
    """
    if len(url) > _MAX_URL_CHARS:
        raise ManualAddError("bad_url")
    try:
        host = url_host(url)
    except FetchError as exc:
        raise ManualAddError(exc.kind) from None
    if is_denied(host, cfg.http.extra_denied_domains):
        raise ManualAddError("denied_domain")
    system = not_read_system(url)
    if system is not None:
        raise ManualAddError("not_read_system", system)
    if not is_http_url(url):
        raise ManualAddError("bad_url")
    return host


def raw_job_from_url(
    url: str,
    client: HttpGetter,
    cfg: SourcesConfig,
    adapters: Mapping[AtsKind, FeedAdapter],
) -> RawJob:
    """Read the job at a pasted link. Raises ManualAddError(kind)."""
    link = url.strip()
    host = _checked_host(link, cfg)
    try:
        known = board_from_job_url(link)
        if known is not None and known[0] in adapters:
            raw = _from_adapter(known, adapters, client)
            if raw is None:
                raise ManualAddError("no_jobs_found")
            return raw
        return _from_page(link, host, client, cfg)
    except ManualAddError:
        raise
    except NotReadSystemError as exc:  # a redirect hop onto such a system: never requested
        raise ManualAddError(exc.kind, exc.system) from None
    except FetchError as exc:
        raise ManualAddError(exc.kind) from None
    except Exception as exc:  # a source that misbehaved: a plain refusal, never a crash
        logger.warning("manual add: read failed: %s", type(exc).__name__)
        raise ManualAddError("internal") from None


def _from_adapter(
    known: tuple[AtsKind, str, str, Region],
    adapters: Mapping[AtsKind, FeedAdapter],
    client: HttpGetter,
) -> RawJob | None:
    kind, token, job_id, region = known
    return adapters[kind].fetch_one(token, job_id, client, region=region)


def _from_page(link: str, host: str, client: HttpGetter, cfg: SourcesConfig) -> RawJob:
    page = client.get(link, accept="text/html")
    if page.content_type and "html" not in page.content_type.lower():
        raise ManualAddError("bad_content_type")
    html = page.text()
    max_chars = cfg.jobs.max_description_chars
    company = _company_name(html, host)
    key = canonical_url(link)
    for posting in job_postings(html, page.url):
        raw = posting_to_raw(
            posting,
            page_url=link,
            company_name=company,
            source_kind="manual",
            source_key="manual",
            external_id=_sha256(key),
            max_chars=max_chars,
        )
        if raw is not None:
            return raw
    soup = BeautifulSoup(html, "lxml")
    title = _page_title(soup)
    if not title:
        raise ManualAddError("no_jobs_found")
    # Every field is valid: the link passed _checked_host, the title and company are not empty.
    return RawJob(
        source_kind="manual",
        source_key="manual",
        external_id=_sha256(key),
        title=title[:300],
        company_name=company[:200],
        url=link,
        description_text=main_text(html, max_chars),
    )


def _meta(soup: BeautifulSoup, name: str) -> str:
    tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
    content = tag.get("content") if tag is not None else None
    return " ".join(str(content).split()) if content else ""


def _page_title(soup: BeautifulSoup) -> str:
    title = _meta(soup, "og:title")
    if not title and soup.title is not None:
        title = " ".join(soup.title.get_text().split())
    return title


def _company_name(html: str, host: str) -> str:
    """og:site_name, else the first label of the registrable domain, capitalised."""
    name = _meta(BeautifulSoup(html, "lxml"), "og:site_name")
    if name:
        return name
    label = registrable_domain(host).split(".", 1)[0]
    return label.replace("-", " ").title() or host


def raw_job_from_text(
    title: str,
    company: str,
    text: str,
    location: str,
    url: str | None,
    cfg: SourcesConfig,
) -> RawJob:
    """A job from pasted text. Needs a title, a company and at least 200 characters of text."""
    title = " ".join(title.split())
    company = " ".join(company.split())
    body = text.strip()
    if not title or not company or len(body) < MIN_TEXT_CHARS:
        raise ManualAddError("no_jobs_found")
    link = url.strip() if url and url.strip() else None
    if link is not None and len(link) > _MAX_URL_CHARS:
        raise ManualAddError("bad_url")
    identity = canonical_url(link) if link else body
    external_id = _sha256(identity)
    max_chars = cfg.jobs.max_description_chars
    try:
        return RawJob(
            source_kind="manual",
            source_key="manual",
            external_id=external_id,
            title=title[:300],
            company_name=company[:200],
            location_raw=" ".join(location.split())[:500],
            url=link or f"{_PLACEHOLDER_HOST}{external_id}",
            description_text=body[:max_chars],
        )
    except ValueError:
        raise ManualAddError("bad_url") from None
