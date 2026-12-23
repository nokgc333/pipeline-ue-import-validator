import re
import tomllib
from pathlib import Path

from pipeline_ue_import_validator import __version__

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_version_is_semver_core() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__) is not None


def test_version_matches_project_metadata() -> None:
    metadata = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert metadata["project"]["version"] == __version__
