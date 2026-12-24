"""Ashby Job Posting API adapter (source A, ARCHITECTURE section 12.2, ADR-012).

Reads only the public, documented feed:
GET https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=false
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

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
from jobhunter.sources.urls import JOB_ID_RE, TOKEN_RE, first_segment

logger = logging.getLogger(__name__)

_API_HOST: Final = "api.ashbyhq.com"
_PAGE_HOST: Final = "jobs.ashbyhq.com"
_BASE: Final = f"https://{_API_HOST}/posting-api/job-board"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_WORKPLACE: Final[dict[str, Workplace]] = {
    "remote": "remote",
    "hybrid": "hybrid",
    "onsite": "onsite",
    "on-site": "onsite",
}


class _Secondary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    location: str | None = None


class _AshbyJob(BaseModel):
    """The documented fields of one Ashby job that we use. Unknown fields are ignored."""

    model_config = ConfigDict(extra="ignore")

    id: str | None = None  # in the live feed, not in the docs: else the last part of jobUrl
    title: str
    jobUrl: str
    applyUrl: Any = None  # any value: a bad apply link is dropped, never the job
    location: str | None = None
    secondaryLocations: list[_Secondary] = Field(default_factory=list)
    department: str | None = None
    team: str | None = None
    isListed: StrictBool = True  # JSON true or false only: 0 or "false" makes the entry invalid
    isRemote: bool | None = None
    workplaceType: str | None = None
    employmentType: str | None = None
    descriptionPlain: str | None = None
    descriptionHtml: str | None = None
    publishedAt: str | None = None

    def external_id(self) -> str | None:
        return self.id or _id_from_url(self.jobUrl)


def _id_from_url(job_url: str) -> str | None:
    """The last path part of a job link. None when it is empty or urlsplit cannot read the link."""
    try:
        path = urlsplit(job_url).path
    except ValueError:
        return None
    return path.rstrip("/").rsplit("/", 1)[-1] or None


def _parse_time(value: str | None) -> datetime | None:
    """An ISO 8601 time. A time without zone counts as UTC. Unreadable gives None."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        # In UTC here: year 1 or 9999 with an offset overflows, and must not cost the job.
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _raw_job(fields: dict[str, Any]) -> RawJob:
    """The RawJob. When RawJob refuses the apply link, the link is dropped, not the job.

    RawJob's own rules decide, so no copy of them here can fall behind (B3-a).
    Raises ValueError (pydantic's ValidationError) when another field is unusable.
    """
    try:
        return RawJob.model_validate(fields)
    except ValidationError:
        return RawJob.model_validate({**fields, "apply_url": None})


def _locations(job: _AshbyJob) -> str:
    names = [job.location, *(s.location for s in job.secondaryLocations)]
    unique = dict.fromkeys(" ".join(n.split()) for n in names if n and n.strip())
    return "; ".join(unique)


def _workplace(job: _AshbyJob) -> Workplace:
    hint = _WORKPLACE.get((job.workplaceType or "").lower())
    if hint:
        return hint
    return "remote" if job.isRemote else "unknown"


def _guess_company(name: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_.]+", name) if part) or name


def _checked_name(name: str | None) -> str:
    if not name:
        raise FetchError("board_not_found")
    if not _NAME_RE.match(name):
        raise FetchError("bad_url")
    return name


def _readable_id(entry: object) -> str | None:
    """The id of a raw entry, by the same rule as _AshbyJob.external_id. Never raises."""
    if not isinstance(entry, dict):
        return None
    raw, job_url = entry.get("id"), entry.get("jobUrl")
    if isinstance(raw, str) and raw:
        return raw
    return _id_from_url(job_url) if isinstance(job_url, str) else None


class AshbySource:
    """Reads one Ashby job board."""

    kind: SourceKind = "ashby"

    def __init__(self, cfg: SourcesConfig) -> None:
        self._cfg = cfg

    # ------------------------------------------------------------------ public

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """All listed jobs of the company's board. Never raises."""
        result = SourceResult()
        try:
            self._fetch(spec, client, result)
        except FetchError as exc:
            result.complete = False
            result.error_kind = "board_not_found" if exc.kind == "http_404" else exc.kind
        except Exception as exc:
            logger.warning("ashby fetch failed: %s", type(exc).__name__)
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
        """One job for a pasted link: the board is read and the id picked. None when not found.

        Raises FetchError when the board cannot be read. region is part of the common
        signature; Ashby has one API host, so it is ignored.
        """
        name = _checked_name(token)
        try:
            entries = self._read_board(name, client)
        except FetchError as exc:
            if exc.kind == "http_404":
                return None
            raise
        for entry in entries:
            try:
                job = _AshbyJob.model_validate(entry)
                if job.external_id() == job_id:
                    return self._to_raw(job, name, company_name or "") if job.isListed else None
            except ValueError:
                continue
        return None

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        """The board, the same call as a full read. Never raises. region is ignored."""
        try:
            return self._probe(token, client)
        except FetchError as exc:
            return FeedProbe(
                system="ashby",
                token=token,
                status="not_found" if exc.kind == "http_404" else "unsure",
                error_kind="board_not_found" if exc.kind == "http_404" else exc.kind,
            )
        except Exception as exc:
            logger.warning("ashby probe failed: %s", type(exc).__name__)
            return FeedProbe(system="ashby", token=token, status="unsure", error_kind="internal")

    # ----------------------------------------------------------------- private

    def _probe(self, token: str, client: HttpGetter) -> FeedProbe:
        name = _checked_name(token)
        listed = [
            entry
            for entry in self._read_board(name, client)
            if not (isinstance(entry, dict) and entry.get("isListed") is False)
        ]
        titles = [
            e["title"] for e in listed if isinstance(e, dict) and isinstance(e.get("title"), str)
        ]
        return FeedProbe(
            system="ashby",
            token=name,
            status="found" if listed else "empty",
            job_count=len(listed),
            sample_titles=titles[: self._cfg.finder.sample_titles],
            board_url=board_page_url(name, "global"),
        )

    @staticmethod
    def _read_board(name: str, client: HttpGetter) -> list[Any]:
        url = f"{_BASE}/{name}?includeCompensation=false"
        data = client.get(url, accept="application/json").parse_json()
        entries = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(entries, list):
            raise FetchError("schema")
        return entries

    def _fetch(self, spec: CompanySpec, client: HttpGetter, result: SourceResult) -> None:
        name = _checked_name(spec.ats_token)
        entries = self._read_board(name, client)
        result.pages_fetched += 1
        for entry in entries:
            self._add_entry(entry, name, spec.name, result)
        result.complete = True

    def _add_entry(self, entry: Any, name: str, company: str, result: SourceResult) -> None:
        if isinstance(entry, dict) and entry.get("isListed") is False:
            return  # reachable only by direct link: not part of the public list
        external_id = _readable_id(entry)
        if external_id:
            result.seen_external_ids.add(external_id)
        try:
            raw = self._to_raw(_AshbyJob.model_validate(entry), name, company)
        except ValueError:
            result.skipped_invalid += 1
            return
        result.jobs.append(raw)

    def _to_raw(self, job: _AshbyJob, name: str, company: str) -> RawJob:
        """Raises ValueError (pydantic's ValidationError too) for an unusable entry."""
        external_id = job.external_id()
        if not external_id:
            raise ValueError("no id")
        max_chars = self._cfg.jobs.max_description_chars
        text = (job.descriptionPlain or "").strip() or html_to_text(
            job.descriptionHtml or "", max_chars
        )
        return _raw_job(
            {
                "source_kind": "ashby",
                "source_key": name.lower(),
                "external_id": external_id,
                "title": job.title,
                "company_name": company or _guess_company(name),
                "location_raw": _locations(job),
                "workplace_hint": _workplace(job),
                "url": job.jobUrl,
                "apply_url": job.applyUrl,
                "description_text": text[:max_chars].rstrip(),
                "posted_at": _parse_time(job.publishedAt),
                "departments": list(
                    dict.fromkeys(d for d in (job.department, job.team) if d and d.strip())
                ),
                "employment_type": job.employmentType or None,
            }
        )


# --------------------------------------------------------------- host rules (design 2.2 C)


def _board_from_url(parts: UrlParts) -> DetectedBoard | None:
    """The board named by a public board page or a posting-API link."""
    host, segments, _query = parts
    if host not in (_PAGE_HOST, _API_HOST):
        return None
    if len(segments) >= 3 and segments[:2] == ["posting-api", "job-board"]:
        name = segments[2] if TOKEN_RE.match(segments[2]) else None
    else:
        name = first_segment(segments)
    return DetectedBoard(system="ashby", token=name) if name else None


def _job_from_url(parts: UrlParts) -> tuple[str, str, Region] | None:
    """(board name, job id, region) of a link jobs.ashbyhq.com/{name}/{id}."""
    host, segments, _query = parts
    if host != _PAGE_HOST or len(segments) < 2:
        return None
    name, job_id = first_segment(segments), segments[1]
    if not name or not JOB_ID_RE.match(job_id):
        return None
    return name, job_id, "global"


def _is_feed_url(host: str, path: str) -> bool:
    """The API host gets the feed size limit (any path, as before the registry)."""
    return host.lower() == _API_HOST


def board_page_url(token: str, region: Region) -> str:
    """The public board page, for the owner to open by hand (one host for every region)."""
    return f"https://{_PAGE_HOST}/{token}"


def candidates(slug: str) -> list[str]:
    """Board names to try for a company slug: the slug, then the slug without hyphens."""
    return [token for token in dict.fromkeys((slug, slug.replace("-", ""))) if token]


def _make(cfg: SourcesConfig, title_matches: Callable[[str], bool]) -> AshbySource:
    """Ashby's one call holds every job in full, so the title filter is not needed."""
    return AshbySource(cfg)


INFO: Final = AdapterInfo(
    kind="ashby",
    label="Ashby",
    make=_make,
    board_from_url=_board_from_url,
    job_from_url=_job_from_url,
    is_feed_url=_is_feed_url,
    board_page_url=board_page_url,
    candidates=candidates,
)
