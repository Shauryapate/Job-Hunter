"""robots.txt rules (hard rule 5, ADR-012 point 2), read with protego (RFC 9309).

2xx: the file's rules apply (longest match wins, "*" and "$" work, Allow wins a tie).
4xx except 429: no rules, everything is allowed.
429, 5xx or no answer: nothing on that host may be read in this run.
"""

from __future__ import annotations

import logging
from typing import Final

from protego import Protego

MAX_ROBOTS_BYTES: Final[int] = 500 * 1024  # RFC 9309: parse at least the first 500 KiB
DEFAULT_AGENT: Final[str] = "JobHunterBot"

logger = logging.getLogger(__name__)


class RobotsPolicy:
    """What one host's robots.txt allows for our robot."""

    def __init__(
        self,
        parser: Protego | None,
        *,
        agent: str = DEFAULT_AGENT,
        unreachable: bool = False,
    ) -> None:
        self._parser = parser
        self._agent = agent
        self.unreachable = unreachable  # True: deny everything (429, 5xx, no answer, bad file)

    @classmethod
    def allow_all(cls) -> RobotsPolicy:
        """No rules (robots.txt answered 4xx)."""
        return cls(None)

    @classmethod
    def deny_all(cls) -> RobotsPolicy:
        """Host must not be read (robots.txt answered 429, 5xx or not at all)."""
        return cls(None, unreachable=True)

    def allows(self, url: str) -> bool:
        """True when our robot may fetch url."""
        if self.unreachable:
            return False
        if self._parser is None:
            return True
        return bool(self._parser.can_fetch(url, self._agent))

    def crawl_delay(self) -> float | None:
        """The Crawl-delay of the group that applies to us, in seconds, or None."""
        if self._parser is None:
            return None
        delay = self._parser.crawl_delay(self._agent)
        return None if delay is None else float(delay)


def policy_from_response(
    status: int | None, body: bytes, agent: str = DEFAULT_AGENT
) -> RobotsPolicy:
    """The policy for a robots.txt answer. status None means the request got no answer."""
    if status is None or status == 429 or status >= 500:
        return RobotsPolicy.deny_all()
    if 400 <= status < 500:
        return RobotsPolicy.allow_all()
    if not 200 <= status < 300:  # 1xx or an unfollowed 3xx: treat as no answer
        return RobotsPolicy.deny_all()
    text = body[:MAX_ROBOTS_BYTES].decode("utf-8-sig", errors="replace")  # a BOM would hide line 1
    try:
        parser = Protego.parse(text)
    except Exception as exc:  # protego is lenient; a crash means we cannot know the rules
        logger.warning("robots.txt could not be parsed (%s)", type(exc).__name__)
        return RobotsPolicy.deny_all()
    return RobotsPolicy(parser, agent=agent)
