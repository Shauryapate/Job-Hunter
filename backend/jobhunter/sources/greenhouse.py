"""Greenhouse Job Board API adapter (source A, ARCHITECTURE section 12.2, ADR-012).

Reads only the public, documented feed (ADR-012 point 8, "Feed size"):
GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs          (the short list: no text)
GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{id}?content=true   (one full job)
GET https://boards-api.greenhouse.io/v1/boards/{token}             (the board name, probe only)

The short list stays small on boards with thousands of jobs. Only a job whose title passes the
role filter is read in full, so a big board costs 1 + (matching jobs) calls. Every listed id is
seen, so closing works as before. A full-job call that fails skips that job and makes the read
incomplete with its error kind (nothing closes); a full-job answer that is not a usable job is
counted in skipped_invalid, like a bad list entry.
"""

from __future__ import annotations

import html
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, StrictInt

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
)
from jobhunter.sources.html_text import html_to_text
from jobhunter.sources.urls import JOB_ID_RE, TOKEN_RE, first_segment

logger = logging.getLogger(__name__)

_API_HOST: Final = "boards-api.greenhouse.io"
_BASE: Final = f"https://{_API_HOST}/v1/boards"
# The public board pages (a board page, an embed script or a job link names the token).
_BOARD_HOSTS: Final = frozenset(
    {
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
        "job-boards.eu.greenhouse.io",
        "boards.eu.greenhouse.io",
    }
)
_JOB_ID_RE = re.compile(r"\d{1,20}")


class _Named(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None


class _GhJob(BaseModel):
    """The documented fields of one Greenhouse job that we use. Unknown fields are ignored."""

    model_config = ConfigDict(extra="ignore")

    id: StrictInt | str  # as _readable_id: true or 2.0 is not an id
    title: str
    absolute_url: str
    location: _Named | None = None
    content: str | None = None  # only in the single-job answer
    first_published: str | None = None
    company_name: str | None = None
    departments: list[_Named] = Field(default_factory=list)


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


def _description(content: str | None, max_chars: int) -> str:
    if not content:
        return ""
    # The feed escapes the HTML once ("&lt;p&gt;"): undo that, then read it as HTML.
    markup = content if "<" in content else html.unescape(content)
    return html_to_text(markup, max_chars)


def _readable_id(entry: object) -> str | None:
    if isinstance(entry, dict):
        raw = entry.get("id")
        if isinstance(raw, int | str) and not isinstance(raw, bool) and str(raw):
            return str(raw)
    return None


def _every_title(title: str) -> bool:
    return True


def _guess_company(token: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_.]+", token) if part) or token


class GreenhouseSource:
    """Reads one Greenhouse board."""

    kind: SourceKind = "greenhouse"

    def __init__(
        self, cfg: SourcesConfig, title_matches: Callable[[str], bool] = _every_title
    ) -> None:
        """``title_matches`` says whether a job is worth reading in full (the pipeline passes
        ``role_family(...) is not None``, as for the careers page reader)."""
        self._cfg = cfg
        self._wanted = title_matches

    # ------------------------------------------------------------------ public

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """All open jobs of the company's board. Never raises."""
        result = SourceResult()
        try:
            self._fetch(spec, client, result)
        except FetchError as exc:
            result.complete = False
            result.error_kind = "board_not_found" if exc.kind == "http_404" else exc.kind
        except Exception as exc:
            logger.warning("greenhouse fetch failed: %s", type(exc).__name__)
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
        """One job for a pasted link. None when it does not exist. Raises FetchError otherwise.

        region is part of the common signature; Greenhouse has one API host, so it is ignored.
        """
        token = _checked_token(token)
        if not _JOB_ID_RE.fullmatch(job_id):
            return None
        try:
            data = _read_job(token, job_id, client)
        except FetchError as exc:
            if exc.kind == "http_404":
                return None
            raise
        try:
            entry = _GhJob.model_validate(data)
            return self._to_raw(entry, token, company_name or entry.company_name)
        except ValueError:
            return None

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        """The board call (for its name), then the short list. Never raises. region is ignored."""
        try:
            return self._probe(token, client)
        except FetchError as exc:
            return FeedProbe(
                system="greenhouse",
                token=token,
                status="not_found" if exc.kind == "http_404" else "unsure",
                error_kind="board_not_found" if exc.kind == "http_404" else exc.kind,
            )
        except Exception as exc:
            logger.warning("greenhouse probe failed: %s", type(exc).__name__)
            return FeedProbe(
                system="greenhouse", token=token, status="unsure", error_kind="internal"
            )

    # ----------------------------------------------------------------- private

    def _probe(self, token: str, client: HttpGetter) -> FeedProbe:
        token = _checked_token(token)
        named = client.get(f"{_BASE}/{token}", accept="application/json").parse_json()
        if not isinstance(named, dict):
            raise FetchError("schema")
        entries = _short_list(token, client)
        name = named.get("name")
        titles = [
            e["title"] for e in entries if isinstance(e, dict) and isinstance(e.get("title"), str)
        ]
        return FeedProbe(
            system="greenhouse",
            token=token,
            status="found" if entries else "empty",
            job_count=len(entries),
            board_name=name if isinstance(name, str) else None,
            sample_titles=titles[: self._cfg.finder.sample_titles],
            board_url=board_page_url(token, "global"),
        )

    def _fetch(self, spec: CompanySpec, client: HttpGetter, result: SourceResult) -> None:
        token = _checked_token(spec.ats_token)
        entries = _short_list(token, client, result)
        for entry in entries:
            self._add_entry(entry, token, spec.name, client, result)
        result.complete = result.error_kind is None

    def _add_entry(
        self, entry: Any, token: str, company: str, client: HttpGetter, result: SourceResult
    ) -> None:
        external_id = _readable_id(entry)
        if external_id:
            result.seen_external_ids.add(external_id)
        try:
            listed = _GhJob.model_validate(entry)
            raw = self._to_raw(listed, token, company)
            if self._wanted(raw.title):
                raw = self._to_raw(
                    self._full_job(token, raw.external_id, client, result), token, company
                )
        except ValueError:
            result.skipped_invalid += 1
            return
        except FetchError as exc:  # this job is skipped; the read is incomplete
            result.error_kind = result.error_kind or exc.kind
            return
        result.jobs.append(raw)

    @staticmethod
    def _full_job(token: str, job_id: str, client: HttpGetter, result: SourceResult) -> _GhJob:
        """The single-job answer of a listed job. Raises FetchError, or ValueError for an id
        that is not a number or an answer that is not a job."""
        if not _JOB_ID_RE.fullmatch(job_id):
            raise ValueError("not a Greenhouse job id")
        result.pages_fetched += 1
        return _GhJob.model_validate(_read_job(token, job_id, client))

    def _to_raw(self, job: _GhJob, token: str, company: str | None) -> RawJob:
        """Raises ValueError (pydantic's too) when the entry cannot make a valid RawJob."""
        return RawJob(
            source_kind="greenhouse",
            source_key=token.lower(),
            external_id=str(job.id),
            title=job.title,
            company_name=company or _guess_company(token),
            location_raw=(job.location.name or "") if job.location else "",
            url=job.absolute_url,
            description_text=_description(job.content, self._cfg.jobs.max_description_chars),
            posted_at=_parse_time(job.first_published),
            departments=[d.name for d in job.departments if d.name],
        )


def _short_list(token: str, client: HttpGetter, result: SourceResult | None = None) -> list[Any]:
    """The short list of the board (no text). Raises FetchError."""
    response = client.get(f"{_BASE}/{token}/jobs", accept="application/json")
    if result is not None:
        result.pages_fetched += 1
    data = response.parse_json()
    entries = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise FetchError("schema")
    return entries


def _read_job(token: str, job_id: str, client: HttpGetter) -> dict[str, Any]:
    """The single-job answer (job_id is checked by the caller). Raises FetchError."""
    url = f"{_BASE}/{token}/jobs/{job_id}?content=true"
    data = client.get(url, accept="application/json").parse_json()
    if not isinstance(data, dict):
        raise FetchError("schema")
    return data


def _checked_token(token: str | None) -> str:
    """The board token must be set and safe to put in a URL path."""
    if not token:
        raise FetchError("board_not_found")
    if not TOKEN_RE.match(token):
        raise FetchError("bad_url")
    return token


# --------------------------------------------------------------- host rules (design 2.2 C)


def _board_from_url(parts: UrlParts) -> DetectedBoard | None:
    """The board named by a board page, an embed script or an API link."""
    host, segments, query = parts
    if host in _BOARD_HOSTS:
        token = _board_token(segments, query)
        return DetectedBoard(system="greenhouse", token=token) if token else None
    if host == _API_HOST:
        wanted = segments[2] if len(segments) > 2 and segments[:2] == ["v1", "boards"] else None
        if wanted and TOKEN_RE.match(wanted):
            return DetectedBoard(system="greenhouse", token=wanted)
    return None


def _board_token(segments: list[str], query: dict[str, list[str]]) -> str | None:
    if segments and segments[0].lower() == "embed":
        wanted = (query.get("for") or [""])[0]
        return wanted if TOKEN_RE.match(wanted) else None
    return first_segment(segments)


def _job_from_url(parts: UrlParts) -> tuple[str, str, Region] | None:
    """(token, job id, region) of a link to one job on a public board page."""
    host, segments, query = parts
    if host not in _BOARD_HOSTS:
        return None
    token: str | None = None
    job_id: str | None = None
    if segments and segments[0].lower() == "embed":  # /embed/job_app?for=acme&token=123
        wanted = (query.get("for") or [""])[0]
        token = wanted if TOKEN_RE.match(wanted) else None
        job_id = (query.get("token") or [""])[0] or None
    elif len(segments) >= 3 and segments[1] == "jobs":
        token, job_id = first_segment(segments), segments[2]
    if not token or not job_id or not JOB_ID_RE.match(job_id):
        return None
    return token, job_id, "global"


def _is_feed_url(host: str, path: str) -> bool:
    """The API host gets the feed size limit (any path, as before the registry)."""
    return host.lower() == _API_HOST


def board_page_url(token: str, region: Region) -> str:
    """The public board page, for the owner to open by hand (one host for every region)."""
    return f"https://job-boards.greenhouse.io/{token}"


def candidates(slug: str) -> list[str]:
    """Tokens to try for a company slug: the slug, then the slug without hyphens."""
    return [token for token in dict.fromkeys((slug, slug.replace("-", ""))) if token]


INFO: Final = AdapterInfo(
    kind="greenhouse",
    label="Greenhouse",
    make=GreenhouseSource,
    board_from_url=_board_from_url,
    job_from_url=_job_from_url,
    is_feed_url=_is_feed_url,
    board_page_url=board_page_url,
    candidates=candidates,
)
