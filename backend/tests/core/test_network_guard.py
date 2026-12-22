"""The autouse network guard in tests/conftest.py (ARCHITECTURE 12.9)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import respx

from tests.conftest import is_loopback_address


@pytest.mark.parametrize(
    "address",
    [("127.0.0.1", 80), ("127.5.5.5", 1), ("::1", 80, 0, 0), ("localhost", 80), "/tmp/x.sock"],
)
def test_loopback_addresses_are_allowed(address: object) -> None:
    assert is_loopback_address(address)


@pytest.mark.parametrize("address", [("93.184.216.34", 80), ("10.0.0.5", 80), ("example.com", 443)])
def test_other_addresses_are_refused(address: object) -> None:
    assert not is_loopback_address(address)


def test_a_loopback_connection_still_works() -> None:
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    client = socket.socket()
    try:
        client.connect(server.getsockname())
    finally:
        client.close()
        server.close()


def test_respx_is_not_affected() -> None:
    with respx.mock:
        respx.get("https://boards.example/x").mock(return_value=httpx.Response(200, text="ok"))
        assert httpx.get("https://boards.example/x").text == "ok"


SCRATCH_TESTS = """
import socket

def test_connects():
    socket.socket().connect(("93.184.216.34", 80))

def test_swallowed():
    try:
        socket.socket().connect_ex(("93.184.216.34", 80))
    except Exception:
        pass
"""


def test_a_real_connection_fails_with_a_clear_message(tmp_path: Path) -> None:
    """Run a scratch test file that opens a real connection, in a separate pytest."""
    (tmp_path / "conftest.py").write_text(
        "from tests.conftest import no_external_network  # noqa: F401\n", encoding="utf-8"
    )
    (tmp_path / "test_scratch.py").write_text(SCRATCH_TESTS, encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-c", "/dev/null", "-q"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2])},
    )
    assert done.returncode == 1
    assert "2 failed" in done.stdout
    assert "Tests must not use the network" in done.stdout
    assert "93.184.216.34" in done.stdout
