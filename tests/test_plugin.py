"""Build the plugin and start it in a fake engine. A real editor has not loaded it yet."""

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from pipeline_ue_import_validator import __version__

ROOT = Path(__file__).parents[1]
NAME = "PipelineUeImportValidator"
# Only the plugin, the standard library and the fake engine can be imported here.
START = """
import os, runpy, sys, tempfile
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
with tempfile.TemporaryDirectory() as folder:
    os.environ["PIPELINE_UE_IMPORT_VALIDATOR_FOLDER"] = folder
    Path(folder, "request.json").write_text('["Content/SM_gone.uasset"]')
    runpy.run_path(str(content / "check_saved_assets_for_uiv.py"))
    print(Path(folder, "result.json").read_text())
"""


def build(output: Path, root: Path = ROOT) -> Path:
    script = str(root / "scripts" / "build_plugin.py")
    run = subprocess.run(
        [sys.executable, script, "--output", str(output)], capture_output=True, text=True
    )
    assert run.returncode == 0, run.stderr
    return Path(run.stdout.strip())


@pytest.fixture(scope="module")
def archive(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build(tmp_path_factory.mktemp("dist"))


def test_the_plugin_has_one_folder_with_its_version_and_licenses(archive: Path) -> None:
    assert archive.name == f"{NAME}-{__version__}.zip"
    with zipfile.ZipFile(archive) as plugin:
        entries = plugin.infolist()
    names = {entry.filename for entry in entries}
    assert {name.split("/")[0] for name in names} == {NAME}
    assert {f"{NAME}/LICENSE", f"{NAME}/Licenses/pipeline-init.txt"} <= names
    # The same source must always give the same bytes, so no time of a file may get in.
    assert {entry.date_time for entry in entries} == {(1980, 1, 1, 0, 0, 0)}
    assert [entry.filename for entry in entries] == sorted(names)


def test_the_descriptor_turns_on_everything_that_the_checks_need(archive: Path) -> None:
    with zipfile.ZipFile(archive) as plugin:
        descriptor = json.loads(plugin.read(f"{NAME}/{NAME}.uplugin"))
    assert descriptor["VersionName"] == __version__
    assert descriptor["Version"] > 0
    assert descriptor["EnabledByDefault"] is True
    assert descriptor["CanContainContent"] is True  # or the editor ignores Content/Python
    assert "Modules" not in descriptor  # no C++
    assert {entry["Name"] for entry in descriptor["Plugins"] if entry["Enabled"]} == {
        "DataValidation",
        "Interchange",
        "InterchangeEditor",
        "PythonScriptPlugin",
    }


def test_only_files_of_the_packages_are_included(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    for folder in ("plugin", "scripts", "src"):
        shutil.copytree(ROOT / folder, copy / folder)
    shutil.copy(ROOT / "LICENSE", copy)
    package = copy / "src" / "pipeline_ue_import_validator"
    for stray in (".DS_Store", "core/model.py.orig", "core/__pycache__/model.cpython-311.pyc"):
        (package / stray).parent.mkdir(exist_ok=True)
        (package / stray).write_bytes(b"stray")
    assert build(tmp_path / "a", copy).read_bytes() == build(tmp_path / "b").read_bytes()


def test_the_plugin_works_without_any_other_installation(
    archive: Path, project: Path, tmp_path: Path
) -> None:
    with zipfile.ZipFile(archive) as plugin:
        plugin.extractall(tmp_path / "Plugins")
    content = tmp_path / "Plugins" / NAME / "Content" / "Python"
    run = subprocess.run(
        [sys.executable, "-I", "-S", "-c", START, str(content), str(ROOT / "tests"), str(project)],
        capture_output=True,
        text=True,
        env={**os.environ, "PIPELINE_INIT_LANG": "en"},
    )
    assert run.returncode == 0, run.stderr
    assert "Import stopped: tree_model_v001.fbx" in run.stdout
    assert "cannot load this saved asset: Content/SM_gone.uasset" in run.stdout
