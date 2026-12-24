"""Lever Postings API adapter (source A, ARCHITECTURE section 12.2, ADR-012).

Reads only the public, documented feed:
GET https://api.lever.co/v0/postings/{site}?mode=json&skip={n}&limit={size}
(api.eu.lever.co for the EU region).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.base import (
    AdapterInfo,
    CompanySpec,
    DetectedBoard,
    FeedProbe,
    FetchError,
    HttpGetter,
    RawJob,
    Region,
    SourceKind,
    SourceResult,
    UrlParts,
    Workplace,
)
from jobhunter.sources.html_text import html_to_text
from jobhunter.sources.urls import JOB_ID_RE, first_segment

logger = logging.getLogger(__name__)

_HOSTS: Final[dict[str, str]] = {"global": "api.lever.co", "eu": "api.eu.lever.co"}
# The public board pages, with the region each one serves.
_BOARD_HOSTS: Final[dict[str, Region]] = {"jobs.lever.co": "global", "jobs.eu.lever.co": "eu"}
_PAGE_HOSTS: Final[dict[Region, str]] = {"global": "jobs.lever.co", "eu": "jobs.eu.lever.co"}
_SITE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_WORKPLACE: Final[dict[str, Workplace]] = {
    "remote": "remote",
    "hybrid": "hybrid",
    "on-site": "onsite",
    "onsite": "onsite",
}


class _Categories(BaseModel):
    model_config = ConfigDict(extra="ignore")

    location: str | None = None
    commitment: str | None = None
    department: str | None = None
    team: str | None = None
    allLocations: list[str] = Field(default_factory=list)


class _LeverList(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str | None = None
    content: str | None = None  # HTML


class _LeverPosting(BaseModel):
    """The documented fields of one Lever posting that we use. Unknown fields are ignored."""

    model_config = ConfigDict(extra="ignore")

    id: str
    text: str
    hostedUrl: str
    applyUrl: Any = None  # any value: a bad apply link is dropped, never the job
    categories: _Categories = Field(default_factory=_Categories)
    workplaceType: str | None = None
    createdAt: Any = None  # milliseconds since 1970
    descriptionPlain: str | None = None
    lists: list[_LeverList] = Field(default_factory=list)
    additionalPlain: str | None = None


def _created(value: object) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _locations(cats: _Categories) -> str:
    names = cats.allLocations or ([cats.location] if cats.location else [])
    unique = list(dict.fromkeys(" ".join(n.split()) for n in names if n and n.strip()))
    return "; ".join(unique)


def _text(post: _LeverPosting, max_chars: int) -> str:
    parts: list[str] = [post.descriptionPlain or ""]
    for section in post.lists:
        parts.append(section.text or "")
        parts.append(html_to_text(section.content or "", max_chars))
    parts.append(post.additionalPlain or "")
    joined = "\n".join(part.strip() for part in parts if part and part.strip())
    return joined[:max_chars].rstrip()


def _raw_job(fields: dict[str, Any]) -> RawJob:
    """The RawJob. When RawJob refuses the apply link, the link is dropped, not the job.

    RawJob's own rules decide, so no copy of them here can fall behind (B3-a).
    Raises ValueError (pydantic's ValidationError) when another field is unusable.
    """
    try:
        return RawJob.model_validate(fields)
    except ValidationError:
        return RawJob.model_validate({**fields, "apply_url": None})


def _readable_id(entry: object) -> str | None:
    if isinstance(entry, dict):
        raw = entry.get("id")
        if isinstance(raw, str) and raw:
            return raw
    return None


def _guess_company(site: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_.]+", site) if part) or site


def _checked_site(site: str | None) -> str:
    if not site:
        raise FetchError("board_not_found")
    if not _SITE_RE.match(site):
        raise FetchError("bad_url")
    return site


class LeverSource:
    """Reads one Lever site."""

    kind: SourceKind = "lever"

    def __init__(self, cfg: SourcesConfig) -> None:
        self._cfg = cfg

    # ------------------------------------------------------------------ public

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """All open jobs of the company's site. Never raises."""
        result = SourceResult()
        try:
            self._fetch(spec, client, result)
        except FetchError as exc:
            result.complete = False
            result.error_kind = "board_not_found" if exc.kind == "http_404" else exc.kind
        except Exception as exc:
            logger.warning("lever fetch failed: %s", type(exc).__name__)
            result.complete = False
            result.error_kind = "internal"
        return result

    def fetch_one(
        self,
        token: str,
        job_id: str,
        client: HttpGetter,
        *,
        region: Region = "global",
        company_name: str | None = None,
    ) -> RawJob | None:
        """One job for a pasted link. None when it does not exist. Raises FetchError otherwise."""
        site = _checked_site(token)
        if not re.fullmatch(r"[A-Za-z0-9-]{1,100}", job_id):
            return None
        url = f"https://{_HOSTS[region]}/v0/postings/{site}/{job_id}?mode=json"
        try:
            data = client.get(url, accept="application/json").parse_json()
        except FetchError as exc:
            if exc.kind == "http_404":
                return None
            raise
        if not isinstance(data, dict):
            raise FetchError("schema")
        try:
            return self._to_raw(_LeverPosting.model_validate(data), site, company_name or "")
        except ValueError:
            return None

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        """The first page of the list. Never raises."""
        try:
            return self._probe(token, client, region)
        except FetchError as exc:
            return FeedProbe(
                system="lever",
                token=token,
                region=region,
                status="not_found" if exc.kind == "http_404" else "unsure",
                error_kind="board_not_found" if exc.kind == "http_404" else exc.kind,
            )
        except Exception as exc:
            logger.warning("lever probe failed: %s", type(exc).__name__)
            return FeedProbe(
                system="lever", token=token, region=region, status="unsure", error_kind="internal"
            )

    # ----------------------------------------------------------------- private

    def _probe(self, token: str, client: HttpGetter, region: Region) -> FeedProbe:
        site = _checked_site(token)
        size = self._cfg.lists.lever_page_size
        entries = _read_page(site, region, 0, size, client)
        titles = [
            e["text"] for e in entries if isinstance(e, dict) and isinstance(e.get("text"), str)
        ]
        return FeedProbe(
            system="lever",
            token=site,
            region=region,
            status="found" if entries else "empty",
            job_count=len(entries),
            more=len(entries) >= size,
            sample_titles=titles[: self._cfg.finder.sample_titles],
            board_url=board_page_url(site, region),
        )

    def _fetch(self, spec: CompanySpec, client: HttpGetter, result: SourceResult) -> None:
        site = _checked_site(spec.ats_token)
        size = self._cfg.lists.lever_page_size
        for page in range(self._cfg.lists.max_list_pages):
            entries = _read_page(site, spec.ats_region, page * size, size, client, result)
            for entry in entries:
                self._add_entry(entry, site, spec.name, result)
            if len(entries) < size:
                result.complete = True
                return
        # Every allowed page was full: there may be more, so the list is not complete.

    def _add_entry(self, entry: Any, site: str, company: str, result: SourceResult) -> None:
        external_id = _readable_id(entry)
        if external_id:
            result.seen_external_ids.add(external_id)
        try:
            raw = self._to_raw(_LeverPosting.model_validate(entry), site, company)
        except ValueError:
            result.skipped_invalid += 1
            return
        result.jobs.append(raw)

    def _to_raw(self, post: _LeverPosting, site: str, company: str) -> RawJob:
        """Raises ValueError (pydantic's ValidationError too) for an unusable entry."""
        cats = post.categories
        departments = [d for d in (cats.department, cats.team) if d and d.strip()]
        return _raw_job(
            {
                "source_kind": "lever",
                "source_key": site.lower(),
                "external_id": post.id,
                "title": post.text,
                "company_name": company or _guess_company(site),
                "location_raw": _locations(cats),
                "workplace_hint": _WORKPLACE.get((post.workplaceType or "").lower(), "unknown"),
                "url": post.hostedUrl,
                "apply_url": post.applyUrl,
                "description_text": _text(post, self._cfg.jobs.max_description_chars),
                "posted_at": _created(post.createdAt),
                "departments": list(dict.fromkeys(departments)),
                "employment_type": cats.commitment or None,
            }
        )


def _read_page(
    site: str,
    region: Region,
    skip: int,
    size: int,
    client: HttpGetter,
    result: SourceResult | None = None,
) -> list[Any]:
    """One page of the list. Raises FetchError."""
    url = f"https://{_HOSTS[region]}/v0/postings/{site}?mode=json&skip={skip}&limit={size}"
    entries = client.get(url, accept="application/json").parse_json()
    if result is not None:
        result.pages_fetched += 1
    if not isinstance(entries, list):
        raise FetchError("schema")
    return entries


# --------------------------------------------------------------- host rules (design 2.2 C)


def _board_from_url(parts: UrlParts) -> DetectedBoard | None:
    """The site named by a public board page (jobs.lever.co/{site})."""
    host, segments, _query = parts
    if host not in _BOARD_HOSTS:
        return None
    site = first_segment(segments)
    return DetectedBoard(system="lever", token=site, region=_BOARD_HOSTS[host]) if site else None


def _job_from_url(parts: UrlParts) -> tuple[str, str, Region] | None:
    """(site, posting id, region) of a link jobs.lever.co/{site}/{id}."""
    host, segments, _query = parts
    if host not in _BOARD_HOSTS or len(segments) < 2:
        return None
    site, job_id = first_segment(segments), segments[1]
    if not site or not JOB_ID_RE.match(job_id):
        return None
    return site, job_id, _BOARD_HOSTS[host]


def _is_feed_url(host: str, path: str) -> bool:
    """Both API hosts get the feed size limit (any path, as before the registry)."""
    return host.lower() in _HOSTS.values()


def board_page_url(token: str, region: Region) -> str:
    """The public board page of the site, for the owner to open by hand."""
    return f"https://{_PAGE_HOSTS[region]}/{token}"


def candidates(slug: str) -> list[str]:
    """Sites to try for a company slug: the slug, then the slug without hyphens."""
    return [token for token in dict.fromkeys((slug, slug.replace("-", ""))) if token]


def _make(cfg: SourcesConfig, title_matches: Callable[[str], bool]) -> LeverSource:
    """Lever reads every posting from the list, so the title filter is not needed."""
    return LeverSource(cfg)


INFO: Final = AdapterInfo(
    kind="lever",
    label="Lever",
    make=_make,
    board_from_url=_board_from_url,
    job_from_url=_job_from_url,
    is_feed_url=_is_feed_url,
    board_page_url=board_page_url,
    candidates=candidates,
)
