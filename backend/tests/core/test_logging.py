import io
import json
import logging
import sys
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


_OWN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpcore")


@pytest.fixture
def clean_loggers(clean_root: None) -> Iterator[None]:
    """Restore uvicorn's and httpx's loggers after a test that runs setup_logging."""
    saved = {
        name: (list(lg.handlers), lg.level, lg.propagate)
        for name in _OWN_LOGGERS
        for lg in [logging.getLogger(name)]
    }
    yield
    for name, (handlers, level, propagate) in saved.items():
        lg = logging.getLogger(name)
        lg.handlers[:] = handlers
        lg.setLevel(level)
        lg.propagate = propagate


def _uvicorn_style_handler() -> logging.Handler:
    """What uvicorn's own log config installs before the app factory runs: plain text."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    return handler


def test_uvicorn_error_masks_an_email_in_an_exception(clean_loggers: None) -> None:
    for name in ("uvicorn", "uvicorn.access"):
        logging.getLogger(name).addHandler(_uvicorn_style_handler())
        logging.getLogger(name).propagate = False
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        setup_logging("INFO")
        try:
            raise RuntimeError("lookup failed for asha.mehta@example.com")
        except RuntimeError:
            logging.getLogger("uvicorn.error").exception("Exception in ASGI application")
    lines = buffer.getvalue().strip().splitlines()
    assert len(lines) == 1, lines
    record = json.loads(lines[0])
    assert record["logger"] == "uvicorn.error"
    assert "asha.mehta" not in buffer.getvalue()
    assert "[email]" in record["exception"]


def test_uvicorn_access_lines_are_json_and_masked(clean_loggers: None) -> None:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        setup_logging("INFO")
        setup_logging("INFO")  # no duplicate handlers
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:5000",
            "GET",
            "/api?m=asha@example.com",
            "1.1",
            200,
        )
        logging.getLogger("uvicorn").info("started with +91 90000 00000")
    lines = [json.loads(line) for line in buffer.getvalue().strip().splitlines()]
    assert [line["logger"] for line in lines] == ["uvicorn.access", "uvicorn"]
    assert lines[0]["message"] == '127.0.0.1:5000 - "GET /api?m=[email] HTTP/1.1" 200'
    assert lines[1]["message"] == "started with [phone]"
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        assert lg.propagate is False
        assert [getattr(h, "_jobhunter", False) for h in lg.handlers] == [True]


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "WARNING"])
def test_httpx_and_httpcore_stay_at_warning(clean_loggers: None, level: str) -> None:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        setup_logging(level)
        logging.getLogger("httpcore.http11").debug("send_request_headers Authorization: Bearer k")
        logging.getLogger("httpx").info("HTTP Request: POST https://api.example.test")
    assert logging.getLogger().level == getattr(logging, level)
    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() == logging.WARNING
    assert buffer.getvalue() == ""
