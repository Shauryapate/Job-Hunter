"""Pinpoint public postings feed adapter (design 3.1, ADR-012 point 8).

Reads only the public feed: GET https://{token}.pinpointhq.com/postings.json
The token is the company's subdomain. The feed has no paging and no dates (a real sample read
on 2026-12-23).
Every request passes ``stay``: a redirect off this exact feed address is never requested.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final
from urllib.parse import urlsplit

from pydantic import ValidationError

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.base import (
    AdapterInfo,
    CompanySpec,
    DetectedBoard,
    ErrorKind,
    FeedProbe,
    FetchError,
    HttpGetter,
    NotReadSystemError,
    ProbeStatus,
    RawJob,
    Region,
    SourceKind,
    SourceResult,
    UrlParts,
    Workplace,
    is_http_url,
    one_line,
)
from jobhunter.sources.html_text import html_to_text
from jobhunter.sources.urls import JOB_ID_RE, ascii_host

logger = logging.getLogger(__name__)

_DOMAIN: Final = "pinpointhq.com"
_FEED_PATH: Final = "/postings.json"
_TOKEN_RE: Final = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_RESERVED: Final = frozenset({"www", "app", "api", "developers", "help", "support", "status"})
_ID_RE: Final = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_TITLE_CHARS: Final = 300
_TYPE_CHARS: Final = 100
_WORKPLACE: Final[dict[str, Workplace]] = {
    "remote": "remote",
    "hybrid": "hybrid",
    "onsite": "onsite",
    "on_site": "onsite",
    "office": "onsite",
}
_SECTIONS: Final = ("key_responsibilities", "skills_knowledge_expertise", "benefits")


# ------------------------------------------------------------------ token and addresses


def _checked_token(token: str | None) -> str:
    """The subdomain in lower case. Missing: board_not_found; bad or reserved: bad_url."""
    if not token:
        raise FetchError("board_not_found")
    name = token.lower()
    if not _TOKEN_RE.match(name) or name in _RESERVED:
        raise FetchError("bad_url")
    return name


def _host(token: str) -> str:
    return f"{token}.{_DOMAIN}"


def feed_url(token: str) -> str:
    return f"https://{_host(token)}{_FEED_PATH}"


def _on_feed(token: str) -> Callable[[str], bool]:
    """stay and the final-URL check: https, exactly this token's host, exactly /postings.json,
    no port and no query (a query could filter the list and hide jobs)."""

    def check(url: str) -> bool:
        try:
            parts = urlsplit(url)
            host = ascii_host(parts.hostname or "")
            port = parts.port
        except ValueError:
            return False
        return (
            parts.scheme.lower() == "https"
            and host == _host(token)
            and port is None
            and parts.path == _FEED_PATH
            and not parts.query
        )

    return check


def _subdomain(host: str) -> str | None:
    """The one-label subdomain of a pinpointhq.com host when it can be a board, else None."""
    suffix = "." + _DOMAIN
    if not host.endswith(suffix):
        return None
    sub = host[: -len(suffix)]
    return sub if _TOKEN_RE.match(sub) and sub not in _RESERVED else None


# ------------------------------------------------------------------ entry fields


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _name(value: object) -> str:
    """The ``name`` of a {"id", "name"} object, else ""."""
    return _text(value.get("name")).strip() if isinstance(value, dict) else ""


def readable_id(entry: object) -> str | None:
    """The posting ``id`` (not ``job.id``). A JSON number becomes a string. Never raises."""
    if not isinstance(entry, dict):
        return None
    raw = entry.get("id")
    if isinstance(raw, int) and not isinstance(raw, bool):
        raw = str(raw)
    return raw if isinstance(raw, str) and _ID_RE.match(raw) else None


def _job_url(entry: dict[str, Any], token: str) -> str | None:
    """``url`` when it is a usable link on this board's host, else the host plus ``path``, else
    None. Usable is the rule RawJob checks (is_http_url): a link it would refuse, such as one
    with a bad port, falls back to ``path`` like an unreadable one."""
    url = _text(entry.get("url"))
    if is_http_url(url) and ascii_host(urlsplit(url).hostname or "") == _host(token):
        return url
    path = _text(entry.get("path"))
    if path.startswith("/") and not path.startswith("//"):
        return f"https://{_host(token)}{path}"
    return None


def _deadline(value: object) -> tuple[datetime, bool] | None:
    """(time, date only) of ``deadline_at``; unreadable gives None.

    UNCONFIRMED: a real sample read on 2026-12-23 had deadline_at null on every posting, so the
    form is not known.
    ISO 8601 is assumed; a plain date is valid through that whole day.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        aware = parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        return aware.astimezone(UTC), len(text) <= 10
    except (ValueError, OverflowError):
        return None


def _expired(entry: dict[str, Any], now: datetime) -> bool:
    found = _deadline(entry.get("deadline_at"))
    if found is None:
        return False
    until, date_only = found
    return now.date() > until.date() if date_only else now > until


def _workplace(entry: dict[str, Any]) -> Workplace:
    return _WORKPLACE.get(_text(entry.get("workplace_type")).strip().lower(), "unknown")


def _departments(entry: dict[str, Any]) -> list[str]:
    raw_job = entry.get("job")
    job: dict[str, Any] = raw_job if isinstance(raw_job, dict) else {}
    names = [
        _name(job.get("department")) or _name(entry.get("department")),
        _name(job.get("division")) or _name(entry.get("division")),
    ]
    return list(dict.fromkeys(name for name in names if name))


def _description(entry: dict[str, Any], max_chars: int) -> str:
    """description, then each header and section; empty parts left out; cut once."""
    parts = [html_to_text(_text(entry.get("description")), max_chars)]
    for key in _SECTIONS:
        body = html_to_text(_text(entry.get(key)), max_chars)
        if body:
            parts += [one_line(_text(entry.get(f"{key}_header"))), body]
    return "\n\n".join(part for part in parts if part)[:max_chars].rstrip()


def _employment(entry: dict[str, Any]) -> str | None:
    text = one_line(_text(entry.get("employment_type_text")) or _text(entry.get("employment_type")))
    return text[:_TYPE_CHARS] or None


def _guess_company(token: str) -> str:
    return " ".join(part.capitalize() for part in token.split("-") if part) or token


# ------------------------------------------------------------------ the adapter


class PinpointSource:
    """Reads one Pinpoint board (``{token}.pinpointhq.com``)."""

    kind: SourceKind = "pinpoint"

    def __init__(
        self, cfg: SourcesConfig, now: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._cfg = cfg
        self._now = now

    # ------------------------------------------------------------------ public

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """All postings of the company's board. Never raises."""
        result = SourceResult()
        try:
            self._fetch(spec, client, result)
        except NotReadSystemError as exc:
            result.complete = False
            result.error_kind = "not_read_system"
            result.detected = DetectedBoard(system=exc.system, url=exc.url)
        except FetchError as exc:
            result.complete = False
            result.error_kind = "board_not_found" if exc.kind == "http_404" else exc.kind
        except Exception as exc:
            logger.warning("pinpoint fetch failed: %s", type(exc).__name__)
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
        """One posting for a pasted link (``/postings/{job_id}``). The feed is read once.

        None when the board does not list it (or it expired). Raises FetchError.
        """
        name = _checked_token(token)
        try:
            entries = self._read(name, client)
        except FetchError as exc:
            if exc.kind == "http_404" and not isinstance(exc, NotReadSystemError):
                return None
            raise
        suffix = f"/postings/{job_id}"
        for entry in entries:
            if not isinstance(entry, dict) or readable_id(entry) is None:
                continue
            links = (_text(entry.get("path")), _text(entry.get("url")))
            if any(link.rstrip("/").endswith(suffix) for link in links if link):
                if _expired(entry, self._now()):
                    return None
                try:
                    return self._to_raw(entry, name, company_name or "")
                except ValueError:
                    return None
        return None

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        """One feed read: found (jobs listed), empty, not_found (404 only), unsure. Never raises."""
        base: dict[str, Any] = {"system": "pinpoint", "token": token, "region": region}
        try:
            name = _checked_token(token)
            base |= {"token": name, "board_url": board_page_url(name, region)}
            entries = self._read(name, client)
        except FetchError as exc:
            status: ProbeStatus = "not_found" if exc.kind == "http_404" else "unsure"
            kind: ErrorKind = "board_not_found" if exc.kind == "http_404" else exc.kind
            return FeedProbe(**base, status=status, error_kind=kind)
        except Exception as exc:
            logger.warning("pinpoint probe failed: %s", type(exc).__name__)
            return FeedProbe(**base, status="unsure", error_kind="internal")
        listed = [e for e in entries if isinstance(e, dict) and readable_id(e) is not None]
        titles = [_text(e.get("title")) for e in listed]
        return FeedProbe(
            **base,
            status="found" if listed else "empty",
            job_count=len(listed),
            sample_titles=[t for t in titles if t.strip()][: self._cfg.finder.sample_titles],
        )

    # ----------------------------------------------------------------- private

    @staticmethod
    def _read(token: str, client: HttpGetter) -> list[Any]:
        """The ``data`` list of this token's feed. The one read used by fetch, fetch_one, probe.

        Raises FetchError: OffFeedRedirect for a hop off the feed (never requested),
        board_not_found for a final URL that is not this feed, schema for a wrong shape.
        """
        on_feed = _on_feed(token)
        answer = client.get(feed_url(token), accept="application/json", stay=on_feed)
        if not on_feed(answer.url):  # second guard: the jobs may be another company's
            raise FetchError("board_not_found")
        try:
            data = answer.parse_json()
        except FetchError:
            raise FetchError("schema") from None
        entries = data.get("data") if isinstance(data, dict) else None
        if not isinstance(entries, list):
            raise FetchError("schema")
        return entries

    def _fetch(self, spec: CompanySpec, client: HttpGetter, result: SourceResult) -> None:
        name = _checked_token(spec.ats_token)
        entries = self._read(name, client)
        result.pages_fetched += 1
        now = self._now()
        whole = True
        for entry in entries:
            whole = self._add_entry(entry, name, spec.name, now, result) and whole
        result.complete = whole

    def _add_entry(
        self, entry: Any, token: str, company: str, now: datetime, result: SourceResult
    ) -> bool:
        """Adds one entry. False when the read can no longer be complete (no id, repeated id)."""
        external_id = readable_id(entry)
        if external_id is None or external_id in result.seen_external_ids:
            result.skipped_invalid += 1  # an entry we cannot match could hide a stored job
            return False
        result.seen_external_ids.add(external_id)
        assert isinstance(entry, dict)  # readable_id gives None for anything else
        if _expired(entry, now):
            result.skipped_expired += 1
            return True
        try:
            result.jobs.append(self._to_raw(entry, token, company))
        except ValueError:
            result.skipped_invalid += 1
        return True

    def _to_raw(self, entry: dict[str, Any], token: str, company: str) -> RawJob:
        """Raises ValueError (pydantic's ValidationError too) for an unusable entry."""
        external_id = readable_id(entry)
        url = _job_url(entry, token)
        if external_id is None or url is None:
            raise ValueError("no id or no link")
        max_chars = self._cfg.jobs.max_description_chars
        location = entry.get("location")
        try:
            return RawJob.model_validate(
                {
                    "source_kind": "pinpoint",
                    "source_key": token,
                    "external_id": external_id,
                    "title": one_line(_text(entry.get("title")))[:_TITLE_CHARS],
                    "company_name": company or _guess_company(token),
                    "location_raw": _name(location)[:500],
                    "workplace_hint": _workplace(entry),
                    "url": url,
                    "apply_url": None,  # never built
                    "description_text": _description(entry, max_chars),
                    "posted_at": None,  # the feed has no date
                    "departments": _departments(entry),
                    "employment_type": _employment(entry),
                }
            )
        except ValidationError as exc:
            raise ValueError("invalid entry") from exc


# ------------------------------------------------------------------ registry info


def board_from_url(parts: UrlParts) -> DetectedBoard | None:
    """``{sub}.pinpointhq.com`` with any path is a board (a reserved sub is not)."""
    sub = _subdomain(parts[0])
    return DetectedBoard(system="pinpoint", token=sub) if sub else None


def job_from_url(parts: UrlParts) -> tuple[str, str, Region] | None:
    """``{sub}.pinpointhq.com/[{locale}/]postings/{id}`` -> (sub, id, "global")."""
    host, segments, _query = parts
    sub = _subdomain(host)
    if sub is None:
        return None
    if len(segments) == 3 and segments[1] == "postings":
        segments = segments[1:]
    if len(segments) == 2 and segments[0] == "postings" and JOB_ID_RE.match(segments[1]):
        return sub, segments[1], "global"
    return None


def is_feed_url(host: str, path: str) -> bool:
    return host.endswith("." + _DOMAIN) and path == _FEED_PATH


def board_page_url(token: str, region: Region = "global") -> str:
    return f"https://{_host(token)}/"


def candidates(slug: str) -> list[str]:
    """The slug, then the slug without hyphens, in lower case (the token rule's form)."""
    name = slug.lower()
    return list(dict.fromkeys([name, name.replace("-", "")]))


def _make(cfg: SourcesConfig, title_matches: Callable[[str], bool]) -> PinpointSource:
    return PinpointSource(cfg)


INFO: Final = AdapterInfo(
    kind="pinpoint",
    label="Pinpoint",
    make=_make,
    board_from_url=board_from_url,
    job_from_url=job_from_url,
    is_feed_url=is_feed_url,
    board_page_url=board_page_url,
    candidates=candidates,
)
