import shutil
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

import fake_unreal as fake

EXAMPLES = Path(__file__).parents[1] / "examples"
ADAPTER = "pipeline_ue_import_validator.unreal_adapter"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copytree(EXAMPLES / "Config", tmp_path / "Config")
    shutil.copy(EXAMPLES / "pipeline.toml", tmp_path)
    return tmp_path


@pytest.fixture
def engine(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[ModuleType, list[tuple[str, str]]]]:
    """Install a new fake ``unreal`` module and yield it with its log."""
    module, log = fake.make_module(project)
    monkeypatch.setitem(sys.modules, "unreal", module)
    monkeypatch.setenv("PIPELINE_INIT_LANG", "en")
    monkeypatch.delenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", raising=False)
    for name in [name for name in sys.modules if name.startswith(ADAPTER)]:
        monkeypatch.delitem(sys.modules, name)
    yield module, log
    for name in [name for name in sys.modules if name.startswith(ADAPTER)]:
        del sys.modules[name]
