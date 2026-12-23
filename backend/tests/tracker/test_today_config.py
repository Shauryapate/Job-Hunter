"""config/today.yaml: the real file loads, and every broken file is RunConfigError("today").

make_snippet lives in api/today.py, so its tests are in tests/api/test_today_api.py.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from jobhunter.config import Settings
from jobhunter.pipeline.config import PipelineConfigError
from jobhunter.pipeline.run import RunConfigError, load_today
from jobhunter.tracker.config import TodayConfig, load_today_config

REAL = Path(__file__).resolve().parents[3] / "config" / "today.yaml"
GOOD = {"batch_size": 20, "max_batch": 50, "snippet_chars": 280}
PUBLIC = "config/today.yaml is missing or invalid."


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty temporary config folder that the loaders read from."""
    folder = tmp_path / "config"
    folder.mkdir()
    monkeypatch.setattr(settings, "config_dir", folder)
    return folder


def _write(config_dir: Path, text: str) -> None:
    (config_dir / "today.yaml").write_text(text, encoding="utf-8")


def test_the_real_file_loads() -> None:
    cfg = TodayConfig.model_validate(yaml.safe_load(REAL.read_text(encoding="utf-8")))
    assert cfg.batch_size <= cfg.max_batch
    assert cfg.snippet_chars >= 40


def test_the_real_file_loads_through_load_today(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "config_dir", REAL.parent)
    cfg = load_today()
    assert (cfg.batch_size, cfg.max_batch, cfg.snippet_chars) == (20, 50, 280)


def test_a_good_file_loads(config_dir: Path) -> None:
    _write(config_dir, yaml.safe_dump({"batch_size": 3, "max_batch": 3, "snippet_chars": 40}))
    cfg = load_today_config()
    assert (cfg.batch_size, cfg.max_batch, cfg.snippet_chars) == (3, 3, 40)


def _bad(**changes: object) -> str:
    data: dict[str, object] = dict(GOOD)
    data.update(changes)
    return yaml.safe_dump(data)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("batch_size: [", id="not-yaml"),
        pytest.param(None, id="missing"),
        pytest.param(_bad(colour="blue"), id="unknown-key"),
        pytest.param(_bad(batch_size=0), id="batch-size-0"),
        pytest.param(_bad(batch_size=51), id="batch-over-max"),
        pytest.param(_bad(snippet_chars=5), id="snippet-5"),
        pytest.param(_bad(max_batch=201), id="max-batch-201"),
        pytest.param("- 1\n- 2\n", id="not-a-mapping"),
    ],
)
def test_a_broken_file_is_a_run_config_error_named_today(
    config_dir: Path, text: str | None
) -> None:
    if text is not None:
        _write(config_dir, text)
    with pytest.raises(RunConfigError) as caught:
        load_today()
    assert caught.value.name == "today"
    assert caught.value.public_message == PUBLIC
    assert str(config_dir) not in str(caught.value)


def test_the_loader_alone_raises_the_pipeline_error(config_dir: Path) -> None:
    _write(config_dir, _bad(batch_size=51))
    with pytest.raises(PipelineConfigError, match=r"config/today\.yaml is invalid"):
        load_today_config()
