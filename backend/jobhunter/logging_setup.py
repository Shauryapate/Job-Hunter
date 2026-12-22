"""JSON logging to stdout with personal-data redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# International: a "+" then digits with optional spaces or hyphens.
_PLUS_PHONE = re.compile(r"(?<![\w+])\+\d[\d\s-]{7,16}\d(?!\w)")
# Indian mobile: optional 91 or 0 prefix, then 10 digits starting 6-9, not glued to other digits.
_INDIAN_MOBILE = re.compile(r"(?<![\d.])(?:91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
# Grouped numbers such as 555-123-4567 or (044) 2345 6789, kept only if 10+ digits.
_GROUPED = re.compile(r"(?<![\w.:-])\(?\d{2,5}\)?(?:[\s.-]\d{2,5}){2,4}(?![\w:])")


def _mask_min_digits(minimum: int) -> Callable[[re.Match[str]], str]:
    def replace(match: re.Match[str]) -> str:
        digits = sum(ch.isdigit() for ch in match.group(0))
        return "[phone]" if digits >= minimum else match.group(0)

    return replace


def redact(text: str) -> str:
    """Mask emails and phone numbers in text.

    Rules, kept deliberately simple:
    - Email addresses become [email].
    - A number starting with "+" and having 9+ digits becomes [phone].
    - An Indian mobile (10 digits starting 6-9, optional 91 or 0 prefix, optional one
      space or hyphen after the first 5 digits) becomes [phone].
    - Digit groups separated by single spaces, dots or hyphens become [phone] only when
      they hold 10 or more digits in total.
    - Other bare numbers survive: ids, counts, dates (2026-12-13), times (10:20:30) and
      epoch timestamps (they start with 1). Known trade-off: a bare 10-digit id that
      starts with 6-9 is masked.
    """
    text = _EMAIL.sub("[email]", text)
    text = _PLUS_PHONE.sub(_mask_min_digits(9), text)
    text = _INDIAN_MOBILE.sub("[phone]", text)
    return _GROUPED.sub(_mask_min_digits(10), text)


class RedactingFilter(logging.Filter):
    """Masks emails and phone numbers in the message and in its args."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except (TypeError, ValueError):
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


# uvicorn's own loggers do not propagate to the root, so each gets the JSON handler itself.
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")
# At DEBUG, httpcore logs request headers (API keys), so these stay at WARNING.
QUIET_LOGGERS = ("httpx", "httpcore")


def _attach(logger: logging.Logger, handler: logging.Handler) -> None:
    """Replace the handlers set up earlier by JobHunter (or uvicorn) with handler."""
    for existing in list(logger.handlers):
        if getattr(existing, "_jobhunter", False) or logger is not logging.getLogger():
            logger.removeHandler(existing)
    logger.addHandler(handler)


def setup_logging(level: str = "INFO") -> None:
    """Send JSON log lines to stdout, with emails and phone numbers masked. Safe to call more
    than once. Covers the root logger and uvicorn's own loggers."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter())
    handler._jobhunter = True  # type: ignore[attr-defined]
    root = logging.getLogger()
    _attach(root, handler)
    root.setLevel(level.upper())
    for name in UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(name)
        _attach(uvicorn_logger, handler)
        uvicorn_logger.propagate = False
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
