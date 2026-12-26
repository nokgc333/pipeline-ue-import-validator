"""Check created assets in a fake Unreal Engine. Real engine behavior is not verified here."""

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import fake_unreal as fake

Engine = tuple[ModuleType, list[tuple[str, str]]]
VALID = fake.DataValidationResult.VALID
INVALID = fake.DataValidationResult.INVALID
NOT_VALIDATED = fake.DataValidationResult.NOT_VALIDATED


def static_mesh(path: str = "/Game/Props/SM_rock", **changes: Any) -> fake.StaticMesh:
    values: dict[str, Any] = {
        "size": (100.0, 80.0, 60.0),
        "triangles": [9000, 4000, 1000],
        "simple": 1,
        "static_materials": ["same", "same"],
        "positive_bounds_extension": fake.Vector(0, 0, 0),
        "negative_bounds_extension": fake.Vector(0, 0, 0),
        "asset_import_data": fake.AssetImportData("D:\\work\\rock_model_v001.fbx"),
    }
    return fake.StaticMesh(path, **{**values, **changes})


def skeletal_mesh(**changes: Any) -> fake.SkeletalMesh:
    values = {
        "size": (180, 60, 40),
        "lods": 1,
        "materials": ["skin"],
        "nanite_settings": fake.MeshNaniteSettings(False),
    }
    tags = {"tags": {"Triangles": "70000"}}
    return fake.SkeletalMesh("/Game/Characters/SK_hero", **{**values, **tags, **changes})


def texture(size: str = "2048x1024", path: str = "/Game/Props/T_bark") -> fake.Texture2D:
    return fake.Texture2D(path, tags={"Dimensions": size})


@pytest.fixture
def imported(engine: Engine) -> Callable[..., list[tuple[str, str]]]:
    """Register the hooks, then report an asset to them as the engine does after an import."""
    from pipeline_ue_import_validator.unreal_adapter.startup import register

    module, log = engine
    register()
    register()  # reloading the startup script must not check everything twice
    assert log == []

    def call(asset: Any) -> list[tuple[str, str]]:
        log.clear()
        subsystem = module.get_editor_subsystem(module.ImportSubsystem)
        for function in subsystem.on_asset_post_import.callables:
            function(None, asset)
        return list(log)

    return call


@pytest.fixture
def validate(engine: Engine, imported: object) -> Callable[..., Any]:
    module, _ = engine
    subsystem = module.get_editor_subsystem(module.EditorValidatorSubsystem)
    validate: Callable[..., Any] = subsystem.validate
    return validate


@pytest.mark.parametrize(
    "asset",
    [
        static_mesh(),
        static_mesh(simple=0, convex=2),
        static_mesh(positive_bounds_extension=fake.Vector(9000, 0, 0)),
        static_mesh(negative_bounds_extension=fake.Vector(0, 9000, 0)),
        skeletal_mesh(),
        texture(),
        fake.Material("/Game/Props/M_rock"),
        fake.MaterialInstanceConstant("/Game/Props/MI_rock"),
    ],
)
def test_good_assets_pass(imported: Any, validate: Any, asset: Any) -> None:
    assert imported(asset) == []
    assert validate(asset) == (VALID, [])


@pytest.mark.parametrize(
    ("asset", "rule", "words"),
    [
        (static_mesh("/Game/Props/rock"), "UIV-N001", 'Rename it to "SM_rock"'),
        (static_mesh("/Game/Props/SM_rock-1"), "UIV-N002", "SM_rock-1"),
        (static_mesh(size=(18000.0, 1.0, 1.0)), "UIV-S001", "18,000"),
        (static_mesh(triangles=[82_000, 10, 1]), "UIV-P001", "has 82,000 triangles"),
        (static_mesh(triangles=[9000]), "UIV-L001", ""),
        (static_mesh(simple=0), "UIV-C001", ""),
        (
            static_mesh(complexity=fake.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE),
            "UIV-C001",
            "",
        ),
        (static_mesh(static_materials=["same"] * 5), "UIV-M001", "is 5"),
        (skeletal_mesh(tags={"Triangles": "90000"}), "UIV-P001", "90,000"),
        (skeletal_mesh(materials=["a"] * 7), "UIV-M001", "is 7"),
        (texture("8192x64"), "UIV-T001", "8,192"),
        (fake.Material("/Game/Props/rock"), "UIV-N001", "M_"),
    ],
)
def test_violations_are_reported_and_fail_validation(
    imported: Any, validate: Any, project: Path, asset: Any, rule: str, words: str
) -> None:
    log = imported(asset)
    name = asset.path.rpartition("/")[2]
    assert log[0] == ("log_error", f"Imported, but it cannot be submitted like this: {name}")
    assert [(level, line.split(": ")[0]) for level, line in log[1:]] == [
        ("log_error", f"ERROR {rule} {name}")
    ]
    assert words in log[1][1]
    result, messages = validate(asset)
    assert result is INVALID
    assert messages == [("error", log[1][1])]
    (report,) = (project / "Saved/PipelineReports/ue-import-validator").iterdir()
    data = json.loads(report.read_text(encoding="utf-8"))
    path = asset.path.replace("/Game/", "Content/") + ".uasset"
    assert [(item["rule_id"], item["path"]) for item in data["findings"]] == [(rule, path)]


def test_meshes_are_measured_without_the_full_editor(validate: Any, engine: Engine) -> None:
    """A commandlet has no static mesh subsystem until the module is loaded (seen in UE 5.5.4)."""
    module, _ = engine
    subsystem = module.subsystems.pop(fake.StaticMeshEditorSubsystem)
    loaded = {"StaticMeshEditor": subsystem}
    module.__dict__["load_module"] = lambda name: module.subsystems.update(
        {fake.StaticMeshEditorSubsystem: loaded[name]}
    )
    assert validate(static_mesh()) == (VALID, [])


def test_warnings_do_not_fail_validation(imported: Any, validate: Any) -> None:
    asset = texture("1000x512")
    log = imported(asset)
    assert [level for level, _ in log] == ["log_warning"] and "UIV-T002" in log[0][1]
    assert validate(asset) == (VALID, [("warning", log[0][1])])


def test_validation_measures_again_after_a_fix(validate: Any) -> None:
    asset = static_mesh(triangles=[82_000, 10, 1])
    assert validate(asset)[0] is INVALID
    asset.values["triangles"] = [9000, 10, 1]
    assert validate(asset) == (VALID, [])


@pytest.mark.parametrize(
    ("asset", "rule"),
    [
        (skeletal_mesh(tags={}), "UIV-P001"),
        (static_mesh(simple=-1), "UIV-C001"),
        (static_mesh(triangles=[0]), "UIV-P001"),
        (texture("0x0"), "UIV-T001"),
        (texture("unknown"), "UIV-T001"),
        (static_mesh(nanite=True), "UIV-P001"),
    ],
)
def test_missing_measurements_fail(validate: Any, asset: Any, rule: str) -> None:
    result, messages = validate(asset)
    assert result is INVALID
    assert any("UIV-X002" in text and rule in text for _, text in messages)


def test_nanite_counts_its_own_triangles(validate: Any) -> None:
    # The other count is only the reduced fallback mesh.
    for triangles, expected in (("60000", INVALID), ("40000", VALID)):
        asset = static_mesh(nanite=True, tags={"NaniteTriangles": triangles})
        assert validate(asset)[0] is expected


@pytest.mark.parametrize("make", [static_mesh, skeletal_mesh])
def test_nanite_has_its_own_rules(validate: Any, project: Path, make: Any) -> None:
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    for line in ("max_triangles = 50000\n", "max_triangles = 80000\n"):
        assert line in text
        text = text.replace(line, f"{line}nanite_max_triangles = 9000000\n")
    skeletal = "[tool.ue-import-validator.skeletal_mesh]\n"
    toml.write_text(text.replace(skeletal, f"{skeletal}min_lods = 3\n"), encoding="utf-8")

    def judge(nanite: bool, count: str) -> list[str]:
        asset = make(tags={"NaniteTriangles": count, "Triangles": count})
        asset.values |= {"nanite": nanite, "lods": 1, "triangles": [int(count)]}
        if make is skeletal_mesh:
            asset.values["nanite_settings"] = fake.MeshNaniteSettings(nanite)
        return [text.split()[1] for _, text in validate(asset)[1]]

    assert judge(True, "9000000") == []
    assert judge(True, "9000001") == ["UIV-P001"]
    assert sorted(judge(False, "9000000")) == ["UIV-L001", "UIV-P001"]


@pytest.mark.parametrize(
    ("version", "messages"), [("5.4.4-1+++UE5", 0), ("5.5.4-1+++UE5", 1), ("unknown", 1)]
)
def test_an_unreadable_nanite_setting_is_never_taken_for_off(
    engine: Engine, validate: Any, version: str, messages: int
) -> None:
    engine[0].SystemLibrary = type(  # type: ignore[attr-defined]
        "SystemLibrary", (), {"get_engine_version": staticmethod(lambda: version)}
    )
    asset = skeletal_mesh()
    del asset.values["nanite_settings"]  # as in UE 5.4
    found = validate(asset)[1]
    assert len(found) == messages
    assert all("UIV-X002" in text and "UIV-P001" in text for _, text in found)


def test_assets_without_rules_are_not_touched(imported: Any, validate: Any) -> None:
    for asset in (
        fake.TextureLightProfile("/Game/Props/lamp"),
        fake.CurveLinearColorAtlas("/Game/Props/curves"),
        fake.Object("/Game/Props/sound"),
        static_mesh("/Game/ThirdParty/rock", triangles=[10**6]),
        fake.StaticMesh("/Game/ThirdParty/broken"),  # it is not even measured
    ):
        assert imported(asset) == []
        assert validate(asset) == (NOT_VALIDATED, [])
    assert imported(None) == []  # the engine reports a failed import this way


def test_problems_with_the_check_fail_validation(
    imported: Any, validate: Any, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: object) -> int:
        raise RuntimeError("boom")

    with monkeypatch.context() as patch:
        patch.setattr(fake.StaticMesh, "get_num_lods", broken)
        log = imported(static_mesh())
        assert "cannot be submitted" in log[0][1] and "internal error" in log[1][1]
        assert "Traceback" in log[2][1]
        result, messages = validate(static_mesh())
        assert result is INVALID and "internal error" in messages[0][1]
    (project / "pipeline.toml").unlink()
    assert "pipeline.toml" in imported(static_mesh())[1][1]
    result, messages = validate(static_mesh())
    assert result is INVALID and "pipeline.toml" in messages[0][1]


def test_no_tool_table_checks_nothing(imported: Any, validate: Any, project: Path) -> None:
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text[: text.index("# Every number")], encoding="utf-8")
    asset = static_mesh("/Game/Props/rock", triangles=[10**6])
    assert imported(asset) == []
    assert validate(asset) == (NOT_VALIDATED, [])


def test_kinds_without_any_rule_are_not_validated(
    engine: Engine, validate: Any, project: Path
) -> None:
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    naming = '[tool.ue-import-validator.naming]\nnew_asset = "assign"\n'
    assert naming in text
    toml.write_text(text.replace(naming, ""), encoding="utf-8")
    asset = fake.Material("/Game/Props/rock")
    assert validate(asset) == (NOT_VALIDATED, [])
    # The settings can change between the two calls; the engine then still needs a state.
    (validator,) = engine[0].get_editor_subsystem(fake.EditorValidatorSubsystem).validators.values()
    assert validator.k2_validate_loaded_asset(asset) is VALID


def test_disable_switch_at_startup(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline_ue_import_validator.unreal_adapter.startup import register

    module, log = engine
    monkeypatch.setenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", "1")
    register()
    assert [level for level, _ in log] == ["log_warning"] and "disabled" in log[0][1]
    assert module.get_editor_subsystem(module.ImportSubsystem).on_asset_post_import.callables == []
    assert module.get_editor_subsystem(module.EditorValidatorSubsystem).validators == {}
