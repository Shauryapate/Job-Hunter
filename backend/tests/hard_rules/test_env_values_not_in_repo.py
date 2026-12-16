"""Hard rule 6: no secret value from the real .env appears in any committable file.

Unlike the pattern test, this does not depend on the format of a key. It reads the owner's
.env at test time and looks for each secret value itself. Failure messages name the variable
and the file, never the value.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.hard_rules.common import ROOT, committable_files

SECRET_SUFFIXES = ("KEY", "TOKEN", "SECRET", "PASSWORD")
MIN_LENGTH = 12
MAX_BYTES = 2_000_000
# Public defaults and placeholders that are meant to be in the repo (.env.example, compose).
PUBLIC_DEFAULTS = frozenset({"jobhunter_local", "change_me_local_only"})


def secret_values(env_text: str) -> dict[str, str]:
    """Variable name to value for every secret-looking variable that is worth scanning for."""
    found: dict[str, str] = {}
    for line in env_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        name = name.strip().removeprefix("export ").strip()
        value = value.strip().strip("\"'")
        if (
            name.upper().endswith(SECRET_SUFFIXES)
            and len(value) >= MIN_LENGTH
            and value not in PUBLIC_DEFAULTS
        ):
            found[name] = value
    return found


def files_holding_values(
    root: Path, relative_paths: list[str], secrets: dict[str, str]
) -> list[tuple[str, str]]:
    """(variable name, relative path) for each file whose bytes contain a secret value."""
    needles = {name: value.encode("utf-8") for name, value in secrets.items()}
    hits: list[tuple[str, str]] = []
    for relative in relative_paths:
        path = root / relative
        try:
            if not path.is_file() or path.stat().st_size > MAX_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        hits.extend((name, relative) for name, needle in needles.items() if needle in data)
    return hits


def test_scanner_self_test(tmp_path: Path) -> None:
    fake = "made-up-value-0123456789"
    env = "\n".join(
        [
            "# comment",
            f"DEMO_API_KEY={fake}",
            "SHORT_TOKEN=abc",
            "POSTGRES_PASSWORD=jobhunter_local",
            "export OTHER_SECRET='quoted-secret-value-99'",
            "PLAIN_SETTING=a-long-value-that-is-not-a-secret",
            "EMPTY_KEY=",
        ]
    )
    secrets = secret_values(env)
    assert secrets == {"DEMO_API_KEY": fake, "OTHER_SECRET": "quoted-secret-value-99"}
    (tmp_path / "clean.txt").write_text("nothing here", encoding="utf-8")
    (tmp_path / "leak.txt").write_bytes(b"prefix " + fake.encode() + b" suffix")
    hits = files_holding_values(tmp_path, ["clean.txt", "leak.txt", "missing.txt"], secrets)
    assert hits == [("DEMO_API_KEY", "leak.txt")]
    big = tmp_path / "big.bin"
    big.write_bytes(fake.encode() + b"0" * (MAX_BYTES + 1))
    assert files_holding_values(tmp_path, ["big.bin"], secrets) == []


def test_no_env_secret_value_appears_in_a_committable_file() -> None:
    env_file = ROOT / ".env"
    if not env_file.is_file():
        pytest.skip(".env is absent")
    files = committable_files()
    if files is None:
        pytest.skip("git is not available here")
    assert files is not None
    secrets = secret_values(env_file.read_text(encoding="utf-8", errors="replace"))
    hits = files_holding_values(ROOT, files, secrets)
    assert [f"{name} found in {relative}" for name, relative in hits] == []
