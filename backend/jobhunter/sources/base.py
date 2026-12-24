"""Shared types for job sources (Phase 1 contract, ARCHITECTURE section 12).

The Lead owns this file.

Every source adapter, the polite HTTP client and the pipeline use these types, so they fit together.
"""

from __future__ import annotations

import functools
import json
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal, Protocol, get_args
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:  # pipeline/config.py imports this module at run time: no import back
    from jobhunter.pipeline.config import SourcesConfig

# The hiring-system kinds come first, in registry order (sources/adapters.py ADAPTERS).
SourceKind = Literal[
    "greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable", "careers_page", "manual"
]
SOURCE_KINDS: Final[tuple[SourceKind, ...]] = get_args(SourceKind)
AtsKind = Literal["greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable"]
ATS_KINDS: Final[tuple[AtsKind, ...]] = get_args(AtsKind)
Workplace = Literal["remote", "hybrid", "onsite", "unknown"]
Region = Literal["global", "eu"]

# Short error codes. An error never holds page text, a full URL or personal data.
ErrorKind = Literal[
    "bad_url",  # not a valid absolute http(s) URL
    "not_public_host",  # localhost, a private or reserved IP address
    "denied_domain",  # hard rule 3: a portal that needs a login or forbids automated access
    "robots_disallowed",  # robots.txt says no for this path
    "robots_unreachable",  # robots.txt gave 429, 5xx or no answer: host skipped this run
    "crawl_delay_too_long",  # robots.txt asks for a longer gap than we accept
    "too_many_redirects",
    "too_large",  # the response is bigger than the configured limit
    "timeout",
    "network",  # connection refused, DNS failure, TLS error
    "rate_limited",  # 429 after all retries
    "http_404",
    "http_4xx",  # any other 4xx except 401, 403, 404, 429
    "http_5xx",
    "login_required",  # 401 or 403: "needs a login"; the host is not asked again this run
    "host_circuit_open",  # too many failures for this domain in this run
    "bad_content_type",
    "bad_json",
    "schema",  # the feed does not have the documented shape
    "board_not_found",  # the hiring system says this board, site or name does not exist
    "needs_browser",  # the page shows its jobs only with JavaScript (ADR-005: no headless browser)
    "no_jobs_found",  # the page was read but no job could be found on it
    "not_read_system",  # a URL or redirect hop onto a hiring system we do not read (ADR-012)
    "run_page_cap",  # the run reached its page limit before this company
    "internal",  # a bug: an unexpected exception was caught
]
ERROR_KINDS: Final[tuple[ErrorKind, ...]] = get_args(ErrorKind)

# Error kinds that mean "a person must look at this company" (the company gets needs_manual_check).
MANUAL_CHECK_KINDS: Final[frozenset[ErrorKind]] = frozenset(
    {
        "bad_url",
        "not_public_host",
        "denied_domain",
        "robots_disallowed",
        "crawl_delay_too_long",
        "login_required",
        "board_not_found",
        "needs_browser",
        "no_jobs_found",
        "not_read_system",
        "too_large",  # a board or page bigger than its limit: the owner reads it by hand
    }
)

_CHARSET_RE = re.compile(r"charset=([\w.-]+)", re.IGNORECASE)
_HTTP_URL_RE = re.compile(r"^https?://[^\s/]+", re.IGNORECASE)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_CONTROL_CHARS: Final = "".join(chr(code) for code in (*range(0x20), *range(0x7F, 0xA0)))
# The control characters that are white space: kept by one_line, so they become one space.
CONTROL_SPACE: Final = "\t\n\x0b\x0c\r\x1c\x1d\x1e\x1f\x85"
_DESCRIPTION_KEEPS: Final = "\n\t"


@functools.cache
def _bad_chars(keep: str) -> re.Pattern[str]:
    """Control characters not in keep, and lone surrogates (in a str every surrogate is lone)."""
    removed = "".join(char for char in _CONTROL_CHARS if char not in keep)
    return re.compile(f"[{re.escape(removed)}\ud800-\udfff]")


def clean_text(value: str, *, keep: str = "") -> str:
    """Text read from a feed or a page, cleaned once at the door (ADR-012 point 8).

    Lone surrogates and control characters are removed, except the characters in ``keep``,
    and the text is NFC-normalised. The result can always be encoded as UTF-8. Text without
    such characters only changes by NFC, so ids made with NFKC (jsonld.stable_id) stay the same.
    """
    return unicodedata.normalize("NFC", _bad_chars(keep).sub("", value))


def one_line(value: str) -> str:
    """clean_text on one line: white space, control white space included, becomes one space."""
    return " ".join(clean_text(value, keep=CONTROL_SPACE).split())


class FetchError(Exception):
    """A request that did not give a usable response. The message is the kind and status only."""

    def __init__(self, kind: ErrorKind, status: int | None = None) -> None:
        super().__init__(kind if status is None else f"{kind} ({status})")
        self.kind: ErrorKind = kind
        self.status = status


class NotReadSystemError(FetchError):
    """FetchError("not_read_system"): the link is on a system we never read. Nothing was sent.

    system is "workday", "smartrecruiters", "keka" or "darwinbox"; url is the link that leads
    there. Neither is in the message, so a log line never holds the link (ADR-012 point 8).
    """

    def __init__(self, system: str, url: str) -> None:
        super().__init__("not_read_system")
        self.system = system
        self.url = url


class OffFeedRedirect(FetchError):
    """FetchError("board_not_found"): a feed request was redirected off its feed address.

    The hop was NOT requested, and neither was its robots.txt (ADR-012 point 8 "A feed never
    leaves its own address"). host is the refused hop's host only (public, short), for the owner.
    """

    def __init__(self, host: str) -> None:
        super().__init__("board_not_found")
        self.host = host


class FetchResult(BaseModel):
    """One response from the polite HTTP client."""

    model_config = ConfigDict(frozen=True)

    url: str  # final URL after redirects
    status: int  # 200, or 304 turned into the cached body
    content_type: str
    body: bytes
    from_cache: bool = False

    def text(self) -> str:
        """The body as text, using the charset of the response, else UTF-8 with replacement."""
        match = _CHARSET_RE.search(self.content_type)
        encoding = match.group(1) if match else "utf-8"
        try:
            return self.body.decode(encoding, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def parse_json(self) -> Any:
        """The body parsed as JSON. Raises FetchError("bad_json") for any body it cannot parse.

        That includes JSON nested too deep for the parser (RecursionError), like jsonld.py. A
        number with too many digits is a ValueError. MemoryError is never caught: the client's
        size limit keeps a body small, and running out of memory is not a property of the body.
        """
        try:
            return json.loads(self.body)
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise FetchError("bad_json") from None


class HttpGetter(Protocol):
    """What a source needs from the network. Only sources/http.py implements it for real."""

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        """GET one URL politely. Raises FetchError.

        stay, when given, says whether a URL may be requested as part of this read. For every
        hop (the first URL too) the denylist and the not-read systems are checked first; then
        stay is asked once, before the DNS check, the robots.txt read and the request (a fresh
        cached answer is also asked about the address it was saved from). A no raises
        OffFeedRedirect. None keeps the plain behaviour (careers pages and the like).
        """
        ...


class Clock(Protocol):
    """Time source. Tests pass a fake clock, so no test really waits."""

    def monotonic(self) -> float:
        """Seconds from an arbitrary start, never going back."""
        ...

    def sleep(self, seconds: float) -> None:
        """Wait."""
        ...

    def now(self) -> datetime:
        """The current time, timezone-aware, in UTC."""
        ...


class SystemClock:
    """The real clock."""

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)

    def now(self) -> datetime:
        return datetime.now(UTC)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CompanySpec(_Frozen):
    """What a source needs to know about one watchlist company."""

    company_id: int | None = None
    slug: str
    name: str
    careers_url: str | None = None
    ats: str | None = None  # a hiring-system kind we read (ATS_KINDS), another system name, None
    # board token (greenhouse), site (lever), job board name (ashby), subdomain (pinpoint),
    # careers host (teamtailor), account name (workable)
    ats_token: str | None = None
    ats_region: Region = "global"  # lever only: "eu" uses api.eu.lever.co


def _require_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(UTC)


def is_http_url(value: str) -> bool:
    """True for an absolute http(s) URL that urlsplit can read.

    It needs a host without white space and a valid port (or none). Control characters are
    refused anywhere, because urlsplit silently drops some of them. A bad IPv6 bracket, a bad
    port or a host that changes under NFKC normalisation makes urlsplit raise: that is refused too.
    """
    if not _HTTP_URL_RE.match(value) or _CONTROL_CHARS_RE.search(value):
        return False
    try:
        parts = urlsplit(value)
        host = parts.hostname
        parts.port  # noqa: B018  (raises ValueError for a bad port)
    except ValueError:
        return False
    return host is not None and host != "" and not any(char.isspace() for char in host)


def _http_url(value: str) -> str:
    if not is_http_url(value):
        raise ValueError("must be an absolute http or https URL")
    return value


class RawJob(_Frozen):
    """One opening as a source read it, before normalising. The pipeline stores it."""

    source_kind: SourceKind
    source_key: str = Field(min_length=1, max_length=200)  # board token, site, host, "manual"
    external_id: str = Field(min_length=1, max_length=500)  # unique per source key
    title: str = Field(min_length=1, max_length=300)
    company_name: str = Field(min_length=1, max_length=200)
    location_raw: str = Field(default="", max_length=500)  # "" when unknown
    workplace_hint: Workplace = "unknown"  # only when the feed states it
    url: str = Field(max_length=1000)  # public page of the posting
    apply_url: str | None = Field(default=None, max_length=1000)
    description_text: str = ""  # plain text, already cut to jobs.max_description_chars
    posted_at: datetime | None = None
    departments: list[str] = Field(default_factory=list)
    employment_type: str | None = Field(default=None, max_length=100)

    # Every text field is cleaned (clean_text) before any other rule looks at it (ADR-012).

    @field_validator("title", "company_name", "location_raw", "employment_type", mode="before")
    @classmethod
    def _one_line(cls, value: object) -> object:
        """Cleaned, with white space collapsed. Sources cut too long titles before this."""
        return one_line(value) if isinstance(value, str) else value

    @field_validator("source_key", "external_id", mode="before")
    @classmethod
    def _clean(cls, value: object) -> object:
        return clean_text(value) if isinstance(value, str) else value

    @field_validator("description_text", mode="before")
    @classmethod
    def _description(cls, value: object) -> object:
        """Cleaned; new lines and tabs stay. Every other line break (CR LF, CR, form feed, NEL)
        becomes a new line first, so no two lines are glued together."""
        if not isinstance(value, str):
            return value
        return clean_text("\n".join(value.splitlines()), keep=_DESCRIPTION_KEEPS)

    @field_validator("departments", mode="before")
    @classmethod
    def _departments(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        return [one_line(item) if isinstance(item, str) else item for item in value]

    @field_validator("url", "apply_url", mode="before")
    @classmethod
    def _clean_url(cls, value: object) -> object:
        """Cleaned, then checked: a link that still cannot be read is refused."""
        return _http_url(clean_text(value)) if isinstance(value, str) else value

    @field_validator("posted_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        return _require_aware(value)


class DetectedBoard(_Frozen):
    """A hiring system found on a careers page."""

    system: str  # a hiring-system kind (ATS_KINDS), workday, ... (see sources/detect.py)
    token: str | None = None  # only for the hiring systems we read (ATS_KINDS)
    region: Region = "global"
    url: str | None = Field(default=None, max_length=1000)  # the link found (to check by hand)


class SourceResult(BaseModel):
    """What one source returned for one company. A source never raises: errors go in error_kind."""

    complete: bool = False  # True only when the WHOLE list was read (see close rules)
    jobs: list[RawJob] = Field(default_factory=list)
    seen_external_ids: set[str] = Field(default_factory=set)  # also ids of skipped entries
    skipped_invalid: int = 0  # entries that failed validation (counted, never fatal)
    skipped_expired: int = 0  # entries whose own deadline has passed
    pages_fetched: int = 0  # requests made for this company, cache hits included
    error_kind: ErrorKind | None = None
    detected: DetectedBoard | None = None


class Source(Protocol):
    """One adapter per hiring system, plus the careers page reader."""

    kind: SourceKind

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """Read all open jobs of one company. Never raises: any problem becomes error_kind."""
        ...


ProbeStatus = Literal["found", "empty", "not_found", "unsure"]
PROBE_SAMPLE_TITLES: Final = 3  # the most sample titles a probe keeps (finder.sample_titles)
_PROBE_NAME_CHARS: Final = 200
_PROBE_TITLE_CHARS: Final = 120


class FeedProbe(_Frozen):
    """What one probe learned about one (system, token). Short values only, no page text."""

    system: AtsKind
    token: str
    region: Region = "global"
    status: ProbeStatus
    job_count: int | None = None  # listed jobs seen
    more: bool = False  # True when job_count is only a lower bound (one page read)
    board_name: str | None = None  # the board's own name, when the feed gives one (cut to 200)
    sample_titles: list[str] = Field(default_factory=list)  # at most 3, each cut to 120
    board_url: str | None = Field(default=None, max_length=1000)  # public board page, by hand
    error_kind: ErrorKind | None = None

    @field_validator("board_name", mode="before")
    @classmethod
    def _short_name(cls, value: object) -> object:
        return (one_line(value)[:_PROBE_NAME_CHARS] or None) if isinstance(value, str) else value

    @field_validator("sample_titles", mode="before")
    @classmethod
    def _short_titles(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        titles = [
            one_line(item)[:_PROBE_TITLE_CHARS] if isinstance(item, str) else item for item in value
        ]
        return [title for title in titles if title][:PROBE_SAMPLE_TITLES]


class FeedAdapter(Source, Protocol):
    """A hiring-system adapter: a Source that can also read one job and probe a token."""

    def fetch_one(
        self,
        token: str,
        job_id: str,
        client: HttpGetter,
        *,
        region: Region = "global",
        company_name: str | None = None,
    ) -> RawJob | None:
        """Read one job of a board, or None when the board does not list it. Raises FetchError."""
        ...

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        """The cheapest read that says whether this board exists and lists jobs. Never raises."""
        ...


UrlParts = tuple[str, list[str], dict[str, list[str]]]  # host, path segments, query


@dataclass(frozen=True)
class AdapterInfo:
    """Everything the rest of the code needs to know about one adapter (one per module)."""

    kind: AtsKind
    label: str  # the name the owner sees, for example "Pinpoint"
    make: Callable[[SourcesConfig, Callable[[str], bool]], FeedAdapter]
    board_from_url: Callable[[UrlParts], DetectedBoard | None]  # a board page or API link
    job_from_url: Callable[[UrlParts], tuple[str, str, Region] | None]  # (token, job id, region)
    is_feed_url: Callable[[str, str], bool]  # (host, path): the feed size limit applies
    board_page_url: Callable[[str, Region], str]  # the public board page, for the owner
    candidates: Callable[[str], list[str]]  # company slug -> tokens to probe, best first
