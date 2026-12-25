import ast
import re
import sys
import tomllib
from pathlib import Path

from pipeline_ue_import_validator import __version__

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_version_is_semver_core() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__) is not None


def test_version_matches_project_metadata() -> None:
    metadata = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert metadata["project"]["version"] == __version__


def test_only_stable_parts_of_the_one_dependency_are_imported() -> None:
    metadata = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert metadata["project"]["dependencies"] == ["pipeline-init>=1.0.1,<2"]
    imported = set()
    for file in (PYPROJECT.parent / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                imported |= {f"{node.module}.{alias.name}" for alias in node.names}
    outside = {name for name in imported if name.split(".")[0] not in sys.stdlib_module_names}
    # Every name is in the "Interface stability (1.x)" list of pipeline-init.
    # The engine itself provides "unreal"; the layer tests keep it inside the adapter.
    assert outside - {"unreal"} == {
        "pipeline_init",
        "pipeline_init.Project",
        "pipeline_init.config.project.ConfigWarning",
        "pipeline_init.config.rulesets.RulesetError",
        "pipeline_init.errors.PipelineInitError",
    }


def test_readme_links_work_on_pypi() -> None:
    readme = (PYPROJECT.parent / "README.md").read_text(encoding="utf-8")
    targets = re.findall(r"\]\(([^)]+)\)", readme)
    assert len(targets) > 10
    assert [target for target in targets if not target.startswith("https://")] == []
    # Files of this repository must exist, because these links are not followed anywhere else.
    own = re.compile(r"https://[^/]+/nokgc333/pipeline-ue-import-validator/(?:blob/)?main/([^#]+)")
    files = [match[1] for target in targets if (match := own.match(target))]
    assert len(files) > 5
    assert [file for file in files if not (PYPROJECT.parent / file).is_file()] == []
