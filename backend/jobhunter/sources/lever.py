"""Lever Postings API adapter (source A, ARCHITECTURE section 12.2, ADR-012).

Reads only the public, documented feed:
GET https://api.lever.co/v0/postings/{site}?mode=json&skip={n}&limit={size}
(api.eu.lever.co for the EU region).
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.base import (
    CompanySpec,
    FetchError,
    HttpGetter,
    RawJob,
    Region,
    SourceKind,
    SourceResult,
    Workplace,
)
from jobhunter.sources.html_text import html_to_text

logger = logging.getLogger(__name__)

_HOSTS: Final[dict[str, str]] = {"global": "api.lever.co", "eu": "api.eu.lever.co"}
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

    # ----------------------------------------------------------------- private

    def _fetch(self, spec: CompanySpec, client: HttpGetter, result: SourceResult) -> None:
        site = _checked_site(spec.ats_token)
        host = _HOSTS[spec.ats_region]
        size = self._cfg.lists.lever_page_size
        for page in range(self._cfg.lists.max_list_pages):
            url = f"https://{host}/v0/postings/{site}?mode=json&skip={page * size}&limit={size}"
            entries = client.get(url, accept="application/json").parse_json()
            result.pages_fetched += 1
            if not isinstance(entries, list):
                raise FetchError("schema")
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
