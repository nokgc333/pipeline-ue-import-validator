"""Build the plugin and start it in a fake engine. A real editor has not loaded it yet."""

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from pipeline_ue_import_validator import __version__

ROOT = Path(__file__).parents[1]
# Only the plugin, the standard library and the fake engine can be imported here.
START = """
import runpy, sys
from pathlib import Path
content, tests, project = map(Path, sys.argv[1:])
sys.path[:0] = [str(content), str(tests)]
import fake_unreal as fake
module, log = fake.make_module(project)
sys.modules["unreal"] = module
scope = runpy.run_path(str(content / "init_unreal.py"))
assert "register" not in scope
import pipeline_init, pipeline_ue_import_validator
for package in (pipeline_init, pipeline_ue_import_validator):
    assert Path(package.__file__).is_relative_to(content), package.__file__
from pipeline_ue_import_validator.unreal_adapter import startup
from pipeline_ue_import_validator.unreal_adapter.pipeline import ImportValidatorPipeline
assert len(startup.added_validators) == 1
node = fake.InterchangeStaticMeshFactoryNode("f", "tree", [], {f"s{n}": "m" for n in range(5)})
container = fake.InterchangeBaseNodeContainer(node)
sources = [fake.InterchangeSourceData("tree_model_v001.fbx")]
ImportValidatorPipeline().scripted_execute_pipeline(container, sources, "/Game/Props")
assert not node.is_enabled()
print(log)
"""


def build(output: Path) -> Path:
    script = str(ROOT / "scripts" / "build_plugin.py")
    run = subprocess.run(
        [sys.executable, script, "--output", str(output)], capture_output=True, text=True
    )
    assert run.returncode == 0, run.stderr
    return Path(run.stdout.strip())


@pytest.fixture(scope="module")
def archive(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build(tmp_path_factory.mktemp("dist"))


def test_the_plugin_has_one_folder_with_its_version_and_licenses(archive: Path) -> None:
    assert archive.name == f"PipelineUeImportValidator-{__version__}.zip"
    with zipfile.ZipFile(archive) as plugin:
        names = plugin.namelist()
        descriptor = json.loads(
            plugin.read(f"PipelineUeImportValidator/{archive.stem[:25]}.uplugin")
        )
    assert {name.split("/")[0] for name in names} == {"PipelineUeImportValidator"}
    assert {"LICENSE", "Licenses/pipeline-init.txt"} <= {name.partition("/")[2] for name in names}
    assert not [name for name in names if "__pycache__" in name or name.endswith(".pyc")]
    assert descriptor["VersionName"] == __version__
    assert descriptor["Version"] > 0
    assert descriptor["CanContainContent"] is True  # or the editor ignores Content/Python
    assert "Modules" not in descriptor  # no C++


def test_the_same_source_gives_the_same_bytes(archive: Path, tmp_path: Path) -> None:
    assert build(tmp_path).read_bytes() == archive.read_bytes()


def test_the_plugin_works_without_any_other_installation(
    archive: Path, project: Path, tmp_path: Path
) -> None:
    with zipfile.ZipFile(archive) as plugin:
        plugin.extractall(tmp_path / "Plugins")
    content = tmp_path / "Plugins" / "PipelineUeImportValidator" / "Content" / "Python"
    run = subprocess.run(
        [sys.executable, "-I", "-S", "-c", START, str(content), str(ROOT / "tests"), str(project)],
        capture_output=True,
        text=True,
        env={**os.environ, "PIPELINE_INIT_LANG": "en"},
    )
    assert run.returncode == 0, run.stderr
    assert "Import stopped: tree_model_v001.fbx" in run.stdout
