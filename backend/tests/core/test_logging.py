import io
import json
import logging
from collections.abc import Iterator
from contextlib import redirect_stdout

import pytest

from jobhunter.logging_setup import RedactingFilter, redact, setup_logging


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("mail asha.mehta@example.com now", "mail [email] now"),
        ("A.B+tag@sub.example.co.in,x", "[email],x"),
        ("call +91 90000 00000 today", "call [phone] today"),
        ("call +919000000000 today", "call [phone] today"),
        ("call 9000000000 today", "call [phone] today"),
        ("call 09000000000 today", "call [phone] today"),
        ("call 90000-00000 today", "call [phone] today"),
        ("call 919000000000 today", "call [phone] today"),
        ("phone=9000000000", "phone=[phone]"),
        ("us 555-123-4567 ok", "us [phone] ok"),
        ("us (044) 2345 6789 ok", "us [phone] ok"),
        ("intl +1 415 555 0132 ok", "intl [phone] ok"),
    ],
)
def test_redacts_pii(raw: str, expected: str) -> None:
    assert redact(raw) == expected


@pytest.mark.parametrize(
    "text",
    [
        "job id=1234567 saved",
        "count=42 total=1000000",
        "date 2026-12-13 done",
        "2026-12-13 10:20:30,123 started",
        "2026-12-13T10:20:30+00:00",
        "epoch 1700000000 and 1700000000000",
        "id=12345678901 and id=1234567890123",
        "version 1.2.3 build 20261213",
        "took 1234.567 ms",
        "ratio 100 200 300",
    ],
)
def test_normal_numbers_survive(text: str) -> None:
    assert redact(text) == text


def _record(msg: str, args: object = None) -> logging.LogRecord:
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, args, None)  # type: ignore[arg-type]


def test_filter_masks_message_and_args() -> None:
    flt = RedactingFilter()
    tuple_record = _record(
        "user %s phone %s count %d", ("asha.mehta@example.com", "+91 90000 00000", 3)
    )
    assert flt.filter(tuple_record)
    assert tuple_record.getMessage() == "user [email] phone [phone] count 3"
    dict_record = _record("who %(e)s", ({"e": "asha.mehta@example.com"},))
    flt.filter(dict_record)
    assert dict_record.getMessage() == "who [email]"


@pytest.fixture
def clean_root() -> Iterator[None]:
    root = logging.getLogger()
    saved = (list(root.handlers), root.level)
    yield
    root.handlers[:] = saved[0]
    root.setLevel(saved[1])


def test_setup_logging_emits_json_lines_without_pii(clean_root: None) -> None:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        setup_logging("INFO")
        setup_logging("INFO")  # idempotent: no duplicate lines
        logging.getLogger("jobhunter.test").info("saved for %s id=%d", "asha.mehta@example.com", 77)
        try:
            raise ValueError("bad +91 90000 00000")
        except ValueError:
            logging.getLogger("jobhunter.test").exception("boom")
    lines = buffer.getvalue().strip().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["message"] == "saved for [email] id=77"
    assert first["level"] == "INFO"
    assert first["logger"] == "jobhunter.test"
    second = json.loads(lines[1])
    assert "90000" not in second["exception"]
    assert "[phone]" in second["exception"]
