"""Workable public account feed adapter (ADR-012 point 8, design 3.3).

Reads only the documented public endpoint:
GET https://www.workable.com/api/accounts/{account}?details=true   (the probe leaves out details)

Workable answers that URL with a 302 to
https://apply.workable.com/api/v1/widget/accounts/{account}, keeping the query (a real sample
read on 2026-12-23). That hop is followed only to this exact address with the same account, and only
when apply.workable.com/robots.txt allows it (the client checks it). We never build the widget
URL ourselves. Every other hop is refused before it is requested (``stay``), and the final URL
is checked again after the read. Job pages (``/j/...``, disallowed by robots.txt) are never
requested: their links are only stored.
"""

from __future__ import annotations

import functools
import html
import logging
import re
from datetime import UTC, date, datetime
from typing import Any, Final
from urllib.parse import urlsplit

from pydantic import ValidationError

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.base import (
    AdapterInfo,
    CompanySpec,
    DetectedBoard,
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

logger = logging.getLogger(__name__)

_WWW: Final = "www.workable.com"
_APPLY: Final = "apply.workable.com"
_TOKEN_RE: Final = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_SHORTCODE_RE: Final = re.compile(r"^[A-Za-z0-9]{4,32}$")
_NOT_ACCOUNTS: Final = frozenset({"j", "api", "static", "assets"})  # apply.workable.com/{x}
_WORKPLACE: Final[dict[str, Workplace]] = {
    "remote": "remote",
    "hybrid": "hybrid",
    "on_site": "onsite",
    "onsite": "onsite",
}
_TEXT_PARTS: Final = ("description", "requirements", "benefits")
_LOCATION_CHARS: Final = 500


# ----------------------------------------------------------------- addresses


def _feed_paths(token: str) -> dict[str, str]:
    """host -> the one path of this account's feed on that host."""
    return {_WWW: f"/api/accounts/{token}", _APPLY: f"/api/v1/widget/accounts/{token}"}


def _is_feed_address(url: str, token: str) -> bool:
    """True only for https on www.workable.com or apply.workable.com with this account's exact
    feed path (any query). Used as ``stay`` on every hop and as the final-URL check."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    plain = parts.username is None and parts.password is None and port is None
    return plain and parts.scheme == "https" and _feed_paths(token).get(host) == parts.path


def _checked_token(token: str | None) -> str:
    """The account name in lower case. Missing: board_not_found; bad: bad_url.

    Account names are not case sensitive (they began as {account}.workable.com host names, and
    board_from_url and job_from_url lower-case them too), so "KestrelLabs" is "kestrellabs".
    """
    if not token:
        raise FetchError("board_not_found")
    name = token.lower()
    if not _TOKEN_RE.fullmatch(name):
        raise FetchError("bad_url")
    return name


def _read_account(token: str, client: HttpGetter, *, details: bool) -> tuple[Any, list[Any]]:
    """(the feed's company name, its job entries). Raises FetchError.

    The final URL must be this account's feed: anything else may be another company's list,
    so it is board_not_found and nothing of it is used.
    """
    url = f"https://{_WWW}/api/accounts/{token}" + ("?details=true" if details else "")
    stay = functools.partial(_is_feed_address, token=token)
    answer = client.get(url, accept="application/json", stay=stay)
    if not _is_feed_address(answer.url, token):
        raise FetchError("board_not_found")
    try:
        data = answer.parse_json()
    except FetchError:
        raise FetchError("schema") from None
    entries = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise FetchError("schema")
    return data.get("name"), entries


# ------------------------------------------------------------------- fields


def _text(entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    return value.strip() if isinstance(value, str) else ""


def _shortcode(entry: object) -> str | None:
    if not isinstance(entry, dict):
        return None
    code = entry.get("shortcode")
    return code if isinstance(code, str) and _SHORTCODE_RE.fullmatch(code) else None


def _place(*parts: object) -> str:
    return ", ".join(one_line(p) for p in parts if isinstance(p, str) and one_line(p))


def _location(entry: dict[str, Any]) -> str:
    """Shown locations only. A hidden one is left out, and when every listed location is hidden
    the top-level fields (which repeat the hidden country) are not used either (a real sample read
    on 2026-12-23)."""
    listed = entry.get("locations")
    if isinstance(listed, list) and listed:
        shown = [
            _place(loc.get("city"), loc.get("region"), loc.get("country"))
            for loc in listed
            if isinstance(loc, dict) and loc.get("hidden") in (False, None)
        ]
        text = "; ".join(dict.fromkeys(p for p in shown if p))
    else:
        text = _place(entry.get("city"), entry.get("state"), entry.get("country"))
    return text[:_LOCATION_CHARS]


def _workplace(entry: dict[str, Any]) -> Workplace:
    hint = _WORKPLACE.get(_text(entry, "workplace_type").lower())
    if hint:
        return hint
    return "remote" if entry.get("telecommuting") is True else "unknown"  # never guess onsite


def _on_job_host(url: str) -> bool:
    """True only for https on apply.workable.com, with no port and no user (the form of every
    job link in a real sample read on 2026-12-23). The same host rule as the feed address."""
    if not is_http_url(url):
        return False
    parts = urlsplit(url)  # is_http_url: this never raises, the port is readable
    plain = parts.username is None and parts.password is None and parts.port is None
    return plain and parts.scheme.lower() == "https" and parts.hostname == _APPLY


def _job_link(entry: dict[str, Any], code: str) -> str | None:
    """``url``, else ``shortlink``, the first on Workable's job host. A link on another host is
    never stored: the job gets the form the feed uses, https://apply.workable.com/j/{code}
    (a real sample read on 2026-12-23). None when neither is an http(s) link at all (the entry is
    unusable)."""
    links = [_text(entry, key) for key in ("url", "shortlink")]
    links = [link for link in links if is_http_url(link)]
    if not links:
        return None
    return next((link for link in links if _on_job_host(link)), f"https://{_APPLY}/j/{code}")


def _apply_link(entry: dict[str, Any]) -> str | None:
    """``application_url`` only on Workable's job host; any other link is dropped (never built)."""
    link = _text(entry, "application_url")
    return link if _on_job_host(link) else None


def _description(entry: dict[str, Any], max_chars: int) -> str:
    """description, requirements, benefits as text. The feed sends raw HTML (a real sample read on
    2026-12-23); a part with no tag at all is escaped HTML and is unescaped first, as greenhouse.py
    does."""
    texts = []
    for key in _TEXT_PARTS:
        markup = _text(entry, key)
        if markup:
            text = html_to_text(markup if "<" in markup else html.unescape(markup), max_chars)
            texts.append(text.strip())
    return "\n\n".join(t for t in texts if t)[:max_chars].rstrip()


def _posted(entry: dict[str, Any]) -> datetime | None:
    """published_on, else created_at (also when published_on cannot be read). Unreadable: None."""
    for key in ("published_on", "created_at"):
        moment = _moment(_text(entry, key))
        if moment is not None:
            return moment
    return None


def _moment(value: str) -> datetime | None:
    """An ISO date (00:00 UTC) or time (no zone counts as UTC). Unreadable gives None."""
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), datetime.min.time(), UTC)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _probe(token: str, board: str | None, status: ProbeStatus, **found: Any) -> FeedProbe:
    return FeedProbe(system="workable", token=token, board_url=board, status=status, **found)


def _guess_company(token: str) -> str:
    return " ".join(part.capitalize() for part in token.split("-") if part) or token


# ------------------------------------------------------------------ adapter


class WorkableSource:
    """Reads one Workable account's public job list."""

    kind: SourceKind = "workable"

    def __init__(self, cfg: SourcesConfig) -> None:
        self._cfg = cfg

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """All listed jobs of the account. Never raises."""
        result = SourceResult()
        try:
            self._fetch(spec, client, result)
        except NotReadSystemError as exc:
            result.complete = False
            result.error_kind = exc.kind
            url = exc.url[:1000] if is_http_url(exc.url) else None
            result.detected = DetectedBoard(system=exc.system, url=url)
        except FetchError as exc:
            result.complete = False
            result.error_kind = "board_not_found" if exc.kind == "http_404" else exc.kind
        except Exception as exc:
            logger.warning("workable fetch failed: %s", type(exc).__name__)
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
        """One job for a pasted link: the account is read once and the shortcode picked.

        None when the account or the job is not listed. Raises FetchError otherwise.
        """
        account = _checked_token(token)
        try:
            name, entries = _read_account(account, client, details=True)
        except FetchError as exc:
            if exc.kind == "http_404":
                return None
            raise
        for entry in entries:
            if _shortcode(entry) == job_id and isinstance(entry, dict):
                try:
                    company = company_name or self._name(name, account)
                    return self._to_raw(entry, job_id, account, company)
                except ValueError:
                    return None
        return None

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        """The account without details (about a tenth of the size). Never raises. The probe's
        token is the account name in lower case (the form a confirmed board is stored in).

        found needs at least one entry with a shortcode, read on this account's feed address.
        not_found is a 404 only. A refused redirect or another final address is unsure with
        board_not_found (it may have moved); every other problem is unsure with its kind.
        """
        try:
            account = _checked_token(token)
        except FetchError as exc:  # sends nothing
            return _probe(token, None, "unsure", error_kind=exc.kind)
        board = board_page_url(account, region)
        try:
            name, entries = _read_account(account, client, details=False)
        except FetchError as exc:
            if exc.kind == "http_404":
                return _probe(account, board, "not_found", error_kind="board_not_found")
            return _probe(account, board, "unsure", error_kind=exc.kind)
        except Exception as exc:
            logger.warning("workable probe failed: %s", type(exc).__name__)
            return _probe(account, board, "unsure", error_kind="internal")
        listed = [e for e in entries if _shortcode(e)]
        titles = [e.get("title") for e in listed[: self._cfg.finder.sample_titles]]
        return _probe(
            account,
            board,
            "found" if listed else "empty",
            job_count=len(listed),
            board_name=name if isinstance(name, str) else None,
            sample_titles=[t for t in titles if isinstance(t, str)],
        )

    # ----------------------------------------------------------------- private

    @staticmethod
    def _name(feed_name: object, token: str) -> str:
        if isinstance(feed_name, str) and one_line(feed_name):
            return one_line(feed_name)[:200]
        return _guess_company(token)

    def _fetch(self, spec: CompanySpec, client: HttpGetter, result: SourceResult) -> None:
        account = _checked_token(spec.ats_token)
        name, entries = _read_account(account, client, details=True)
        result.pages_fetched += 1
        company = spec.name or self._name(name, account)
        whole = True
        for entry in entries:
            whole = self._add_entry(entry, account, company, result) and whole
        result.complete = whole

    def _add_entry(self, entry: Any, account: str, company: str, result: SourceResult) -> bool:
        """Adds one entry. False when it makes the read incomplete (no id, or an id twice)."""
        code = _shortcode(entry)
        if code is None or code in result.seen_external_ids:
            result.skipped_invalid += 1  # an entry we cannot match could hide a stored job
            return False
        result.seen_external_ids.add(code)
        try:
            result.jobs.append(self._to_raw(entry, code, account, company))
        except ValueError:
            result.skipped_invalid += 1
        return True

    def _to_raw(self, entry: dict[str, Any], code: str, account: str, company: str) -> RawJob:
        """code is the entry's checked shortcode. Raises ValueError (pydantic's ValidationError
        too) for an unusable entry."""
        url = _job_link(entry, code)
        if url is None:
            raise ValueError("no link")
        department = _text(entry, "department")
        fields = {
            "source_kind": "workable",
            "source_key": account,
            "external_id": code,
            "title": one_line(_text(entry, "title"))[:300],
            "company_name": company,
            "location_raw": _location(entry),
            "workplace_hint": _workplace(entry),
            "url": url,
            "apply_url": _apply_link(entry),
            "description_text": _description(entry, self._cfg.jobs.max_description_chars),
            "posted_at": _posted(entry),
            "departments": [department] if department else [],
            "employment_type": one_line(_text(entry, "employment_type"))[:100] or None,
        }
        try:
            return RawJob.model_validate(fields)
        except ValidationError:  # a bad apply link drops the link, never the job
            return RawJob.model_validate({**fields, "apply_url": None})


# ------------------------------------------------------------ registry info


def board_from_url(parts: UrlParts) -> DetectedBoard | None:
    """apply.workable.com/{account}/... or www.workable.com/api/accounts/{account}.

    The old {account}.workable.com form is not read: Workable has too many product
    subdomains for a safe deny list (design 3.3). apply.workable.com/j/{code} has no account.
    """
    host, segments, _query = parts
    account: str | None = None
    if host == _APPLY and segments and segments[0].lower() not in _NOT_ACCOUNTS:
        account = segments[0].lower()
    elif host == _WWW and len(segments) >= 3 and segments[:2] == ["api", "accounts"]:
        account = segments[2].lower()
    if account and _TOKEN_RE.fullmatch(account):
        return DetectedBoard(system="workable", token=account)
    return None


def job_from_url(parts: UrlParts) -> tuple[str, str, Region] | None:
    """apply.workable.com/{account}/j/{shortcode} -> (account, shortcode, "global")."""
    host, segments, _query = parts
    if host != _APPLY or len(segments) < 3 or segments[1] != "j":
        return None
    account = segments[0].lower()
    if account in _NOT_ACCOUNTS or not _TOKEN_RE.fullmatch(account):
        return None
    return (account, segments[2], "global") if _SHORTCODE_RE.fullmatch(segments[2]) else None


def is_feed_url(host: str, path: str) -> bool:
    """The account feed on either host: these answers get the feed size limit."""
    for prefix, feed_host in (("/api/accounts/", _WWW), ("/api/v1/widget/accounts/", _APPLY)):
        if host == feed_host and path.startswith(prefix):
            return bool(_TOKEN_RE.fullmatch(path[len(prefix) :]))
    return False


def board_page_url(token: str, region: Region = "global") -> str:
    return f"https://{_APPLY}/{token}/"


def candidates(slug: str) -> list[str]:
    """The slug, then the slug without hyphens; only names the token rule accepts."""
    tokens = dict.fromkeys((slug.lower(), slug.lower().replace("-", "")))
    return [token for token in tokens if _TOKEN_RE.fullmatch(token)]


INFO: Final = AdapterInfo(
    kind="workable",
    label="Workable",
    make=lambda cfg, _title_matches: WorkableSource(cfg),
    board_from_url=board_from_url,
    job_from_url=job_from_url,
    is_feed_url=is_feed_url,
    board_page_url=board_page_url,
    candidates=candidates,
)
