"""Remove email addresses and phone numbers before text goes to any LLM (ADR-007)."""

from __future__ import annotations

import re

EMAIL_MARK = "[email]"
PHONE_MARK = "[phone]"

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# "+" country code, then digit groups split by single spaces, dots, hyphens or brackets.
_PLUS_PHONE = re.compile(r"(?<![\w+])\+\d{1,3}(?:[ .-]?\(?\d{1,5}\)?){2,5}(?![\w%])")
_LAST_GROUP = re.compile(r"[ .-]?\(?\d{1,5}\)?$")
_E164_MAX_DIGITS = 15
# Indian mobile: optional 0 or 91 prefix, 10 digits starting 6-9, optional break after 5.
_INDIAN_MOBILE = re.compile(r"(?<![\w.,])(?:0|91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?![\w%]|[.,]\d)")
# Other grouped numbers like (044) 2345 6789 or 555-123-4567; masked only with 10+ digits.
_GROUPED = re.compile(
    r"(?<![\w.,+-])(?:\(\d{2,5}\)[ -]?)?\d{2,5}(?:[ -]\d{2,5}){1,4}(?![\w%]|[.,]\d)"
)


def _digits(text: str) -> int:
    return sum(ch.isdigit() for ch in text)


def _mask_plus(match: re.Match[str]) -> str:
    """Mask a +number; trailing groups past 15 digits (the E.164 maximum) are kept."""
    phone, rest = match.group(0), ""
    while _digits(phone) > _E164_MAX_DIGITS and (tail := _LAST_GROUP.search(phone)):
        phone, rest = phone[: tail.start()], tail.group(0) + rest
    return (PHONE_MARK if _digits(phone) >= 9 else phone) + rest


def _mask_grouped(match: re.Match[str]) -> str:
    return PHONE_MARK if _digits(match.group(0)) >= 10 else match.group(0)


def scrub_contact(text: str) -> str:
    """Replace emails with [email] and phone numbers with [phone].

    Ordinary numbers survive: percentages, counts like 1,200+, years, durations
    like 12s, dates such as 2023-12-13 and version numbers such as 3.12.1.
    Known trade-off: a bare 10-digit number that starts with 6-9 is treated as a phone.
    """
    text = _EMAIL.sub(EMAIL_MARK, text)
    text = _PLUS_PHONE.sub(_mask_plus, text)
    text = _INDIAN_MOBILE.sub(PHONE_MARK, text)
    return _GROUPED.sub(_mask_grouped, text)
