"""Diagnose the setup in a fake Unreal Engine. Real engine behavior is not verified here."""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

import fake_unreal as fake

Engine = tuple[ModuleType, list[tuple[str, str]]]
Diagnose = Callable[[], tuple[bool, list[str]]]
OURS = "/Game/Pipelines/Validator.Validator"
SECTION = "[/Script/InterchangeEngine.InterchangeProjectSettings]\n"


def stacks(**pipelines: list[str]) -> str:
    """Return pipeline stacks in the format of BaseEngine.ini in UE 5.1."""
    items = ",".join(
        f'("{name}", (Pipelines=({",".join(chr(34) + path + chr(34) for path in paths)})))'
        for name, paths in pipelines.items()
    )
    override = 'DefaultPipelineStackOverride=((Materials, "Materials"))'
    return f'({override},PipelineStacks=({items}),DefaultPipelineStack="Assets")'


def settings(content: str, scene: str) -> str:
    return f"[Other]\nA=1\n{SECTION}ContentImportSettings={content}\nSceneImportSettings={scene}\n"


DEFAULT = "/Interchange/Pipelines/Default.Default"
GOOD = settings(
    stacks(Assets=[DEFAULT, OURS], Textures=[DEFAULT, OURS]), stacks(Scene=[DEFAULT, OURS])
)


@pytest.fixture
def diagnose(engine: Engine, project: Path) -> Diagnose:
    module, log = engine
    module.__dict__["assets"] = {
        OURS: fake.InterchangePythonPipelineAsset("ImportValidatorPipeline"),
        DEFAULT: fake.Object("/Interchange/Pipelines/Default"),
        "/Game/Other.Other": fake.InterchangePythonPipelineAsset("OtherPipeline"),
    }
    (project / "Config/DefaultEngine.ini").write_text(GOOD, encoding="utf-8")

    def call() -> tuple[bool, list[str]]:
        from pipeline_ue_import_validator.unreal_adapter.diagnosis import diagnose

        log.clear()
        result = diagnose()
        levels = {"OK": "log", "WARNING": "log_warning", "ERROR": "log_error"}
        assert all(level == levels[line.split(" ")[0]] for level, line in log)
        return result, [line for _, line in log]

    return call


def register() -> None:
    from pipeline_ue_import_validator.unreal_adapter.startup import register

    register()


def problems(lines: list[str]) -> list[str]:
    return [line for line in lines if not line.startswith("OK ")]


def test_complete_setup(diagnose: Diagnose) -> None:
    register()
    result, lines = diagnose()
    assert (result, problems(lines)) == (True, [])
    text = "\n".join(lines)
    for expected in (
        "Unreal Engine 5.5.4",
        "Python 3.",
        "Import Into Level > Scene",
        "example-game",
    ):
        assert expected in text


def test_nothing_is_connected(diagnose: Diagnose, project: Path) -> None:
    (project / "Config/DefaultEngine.ini").unlink()
    result, lines = diagnose()
    found = "\n".join(problems(lines))
    assert result is False
    assert "ERROR Imports are NOT stopped before creation" in found
    assert "check after an import is not connected" in found
    assert "Data Validation check is not connected" in found


@pytest.mark.parametrize(
    ("content", "named"),
    [
        (settings(stacks(Assets=[OURS, DEFAULT]), stacks(Scene=[OURS])), "Assets"),
        (settings(stacks(Assets=[OURS], Textures=[DEFAULT]), stacks(Scene=[OURS])), "Textures"),
        (settings(stacks(Assets=[OURS]), stacks(Scene=[DEFAULT])), "Scene"),
        (settings(stacks(Assets=["/Game/Other.Other"]), stacks(Scene=[OURS])), "Assets"),
        (settings(stacks(Assets=["/Game/Gone.Gone"]), stacks(Scene=[OURS])), "Assets"),
        (settings(stacks(Assets=[]), stacks(Scene=[OURS])), "Assets"),
        (f"{SECTION}ContentImportSettings={stacks(Assets=[OURS])}\n", "Import Into Level"),
        (settings("(Unknown=1)", stacks(Scene=[OURS])), "Import Content"),
        (SECTION, "Import Content, Import Into Level"),
        ("", "Import Content, Import Into Level"),
        (GOOD.replace(SECTION, "[/Script/Other]\n"), "Import Content"),
        (GOOD + SECTION + "SceneImportSettings=()\n", "Import Into Level"),
        (GOOD + SECTION.lower() + "sceneimportsettings=()\n", "Import Into Level"),
        (GOOD + "!ContentImportSettings=ClearArray\n", "Import Content"),
        (GOOD + "~ContentImportSettings=()\n", "Import Content"),
        (GOOD + SECTION.strip() + " // later\nSceneImportSettings=()\n", "Import Into Level"),
        (GOOD.replace('("Textures", (Pip', '("Tex (old)", (Other=1,Pip'), None),
        (GOOD.replace('("Textures", (', '("Textures", (Per=((Pipelines=())),'), "Textures"),
    ],
)
def test_every_stack_must_end_with_the_pipeline(
    diagnose: Diagnose, project: Path, content: str, named: str | None
) -> None:
    register()
    (project / "Config/DefaultEngine.ini").write_text(content, encoding="utf-8")
    result, lines = diagnose()
    if named is None:
        assert result is True
        return
    (problem,) = problems(lines)
    assert result is False
    assert problem.startswith("ERROR Imports are NOT stopped before creation") and named in problem


def test_utf16_settings_are_read(diagnose: Diagnose, project: Path) -> None:
    register()
    (project / "Config/DefaultEngine.ini").write_text(GOOD, encoding="utf-16")
    assert diagnose()[0] is True
    (project / "Config/DefaultEngine.ini").write_bytes(b"\xff\xfe\x00")
    assert "NOT stopped" in problems(diagnose()[1])[0]


@pytest.mark.parametrize("name", ["Enable", "FBX", "GLTF", "OBJ", "PNG", "TGA"])
def test_files_that_bypass_interchange(diagnose: Diagnose, engine: Engine, name: str) -> None:
    register()
    module, _ = engine
    module.__dict__["variables"] = {f"Interchange.FeatureFlags.Import.{name}": False}
    result, lines = diagnose()
    (problem,) = problems(lines)
    assert result is False
    assert "not stopped before creation" in problem and problem.endswith(f"Import.{name}")


def test_ue_5_5_has_no_switch_for_gltf(
    diagnose: Diagnose, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    register()
    variables = engine[0].__dict__["variables"]
    variables["Interchange.FeatureFlags.Import.GLTF"] = None
    assert diagnose()[0] is True
    variables["Interchange.FeatureFlags.Import.FBX"] = None  # no known version lacks this one
    result, lines = diagnose()
    assert result is False and problems(lines)[0].endswith(
        "on: Interchange.FeatureFlags.Import.FBX"
    )
    del variables["Interchange.FeatureFlags.Import.FBX"]
    monkeypatch.setattr(fake.SystemLibrary, "get_engine_version", lambda: "5.4.4-1+++UE5")
    result, lines = diagnose()  # not verified in this version, so it never counts as good
    assert result is False and problems(lines)[0].endswith("Import.GLTF")


def test_settings_problems(diagnose: Diagnose, project: Path) -> None:
    register()
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text[: text.index("# Every number")], encoding="utf-8")
    result, lines = diagnose()
    assert result is False and "nothing is checked" in problems(lines)[0]
    toml.unlink()
    assert "pipeline.toml" in problems(diagnose()[1])[0]


def test_missing_plugins_and_an_old_engine(
    diagnose: Diagnose, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = engine
    monkeypatch.delattr(module, "InterchangeStaticMeshFactoryNode")
    monkeypatch.delattr(module, "EditorValidatorBase")
    monkeypatch.setattr(fake.SystemLibrary, "get_engine_version", lambda: "5.3.2-1+++UE5")
    result, lines = diagnose()
    text = "\n".join(problems(lines))
    assert result is False
    assert "5.4 or later" in text and "Interchange" in text and "Data Validation" in text


def test_disabled_checks(diagnose: Diagnose, monkeypatch: pytest.MonkeyPatch) -> None:
    register()
    monkeypatch.setenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", "1")
    result, lines = diagnose()
    assert result is False and "disabled" in problems(lines)[0]


@pytest.mark.parametrize(("editor", "japanese"), [("ja", True), ("ja-JP", True), ("fr", False)])
def test_the_language_of_the_editor_is_used(
    diagnose: Diagnose, monkeypatch: pytest.MonkeyPatch, editor: str, japanese: bool
) -> None:
    """The launcher starts the editor without LANG on a Mac (seen in UE 5.5.4)."""
    register()
    monkeypatch.delenv("PIPELINE_INIT_LANG")
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8" if japanese else "ja_JP.UTF-8")
    library = fake.InternationalizationLibrary
    monkeypatch.setattr(library, "get_current_language", lambda: editor)
    assert ("接続済み" in "\n".join(diagnose()[1])) is japanese
    monkeypatch.setenv("PIPELINE_INIT_LANG", "en" if japanese else "ja")
    assert ("接続済み" in "\n".join(diagnose()[1])) is not japanese
    monkeypatch.delenv("PIPELINE_INIT_LANG")
    monkeypatch.delattr(library, "get_current_language")  # never stops the checks
    assert ("接続済み" in "\n".join(diagnose()[1])) is not japanese


def test_japanese(diagnose: Diagnose, monkeypatch: pytest.MonkeyPatch, project: Path) -> None:
    monkeypatch.setenv("PIPELINE_INIT_LANG", "ja")
    (project / "Config/DefaultEngine.ini").unlink()
    assert "取り込みは入口では止まりません" in "\n".join(diagnose()[1])
