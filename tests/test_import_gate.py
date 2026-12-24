"""Stop imports in a fake Unreal Engine. Real engine behavior is not verified by these tests."""

import json
import shutil
import struct
import sys
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

import fake_unreal as fake

EXAMPLES = Path(__file__).parents[1] / "examples"
Import = Callable[..., list[tuple[str, str]]]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copytree(EXAMPLES / "Config", tmp_path / "Config")
    shutil.copy(EXAMPLES / "pipeline.toml", tmp_path)
    return tmp_path


@pytest.fixture
def run(project: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Import]:
    module, log = fake.make_module(project)
    monkeypatch.setitem(sys.modules, "unreal", module)
    monkeypatch.setenv("PIPELINE_INIT_LANG", "en")
    monkeypatch.delenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", raising=False)
    adapter = "pipeline_ue_import_validator.unreal_adapter"
    for name in [name for name in sys.modules if name.startswith(adapter)]:
        monkeypatch.delitem(sys.modules, name)

    def call(container: Any, *files: str, folder: str = "/Game/Props") -> list[tuple[str, str]]:
        from pipeline_ue_import_validator.unreal_adapter.pipeline import ImportValidatorPipeline

        log.clear()
        sources = [fake.InterchangeSourceData(name) for name in files or ("rock_model_v001.fbx",)]
        ImportValidatorPipeline().scripted_execute_pipeline(container, sources, folder)
        return list(log)

    yield call
    for name in [name for name in sys.modules if name.startswith(adapter)]:
        del sys.modules[name]


def mesh(
    polygons: int | None = 100, name: str = "SM_rock", slots: int = 1, kind: type | None = None
) -> list[Any]:
    """Return the nodes of a mesh with one LOD, a material and an actor that comes with it."""
    factory = kind or fake.InterchangeStaticMeshFactoryNode
    materials = {f"slot{index}": "same" for index in range(slots)}
    return [
        factory(f"f:{name}", name, [f"lod:{name}"], materials),
        fake.InterchangeStaticMeshLodDataNode(f"lod:{name}", [f"scene:{name}"]),
        fake.InterchangeSceneNode(f"scene:{name}", f"mesh:{name}"),
        fake.InterchangeMeshNode(f"mesh:{name}", polygons),
        fake.InterchangeMaterialFactoryNode(f"mat:{name}", "M_rock"),
        fake.InterchangeActorFactoryNode(f"actor:{name}", name),
    ]


def enabled(container: Any) -> set[bool]:
    return {
        node.is_enabled()
        for node in container.nodes.values()
        if isinstance(node, fake.InterchangeFactoryBaseNode)
    }


def test_violation_disables_every_asset_of_that_file_only(run: Import, project: Path) -> None:
    bad = fake.InterchangeBaseNodeContainer(*mesh(82_000))
    log = run(bad)
    assert enabled(bad) == {False}
    assert log[0] == ("log_error", "Import stopped: rock_model_v001.fbx")
    assert log[1][0] == "log_error"
    assert log[1][1].startswith("ERROR UIV-P001 SM_rock: It has at least 82,000 triangles (max")
    (report,) = (project / "Saved/PipelineReports/ue-import-validator").iterdir()
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["project"] == "example-game"
    assert [(item["rule_id"], item["path"]) for item in data["findings"]] == [
        ("UIV-P001", "Content/Props/SM_rock.uasset")
    ]
    good = fake.InterchangeBaseNodeContainer(*mesh())
    assert run(good) == []
    assert enabled(good) == {True}


def test_all_violations_of_a_file_are_listed(run: Import) -> None:
    container = fake.InterchangeBaseNodeContainer(
        *mesh(82_000), *mesh(name="SM_wall", slots=5), *mesh(name="SM_ok")
    )
    text = "\n".join(line for _, line in run(container))
    assert "UIV-P001 SM_rock" in text and "UIV-M001 SM_wall" in text and "SM_ok" not in text
    assert "number of material slots is 5" in text  # one material in five slots counts five times
    assert enabled(container) == {False}


def test_messages_follow_the_language(run: Import, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIPELINE_INIT_LANG", "ja")
    log = run(fake.InterchangeBaseNodeContainer(*mesh(82_000)))
    assert log[0][1] == "取り込みを止めました: rock_model_v001.fbx"
    assert "三角形が82,000以上あります" in log[1][1]


def test_combined_meshes_are_added_and_unknown_parts_only_lower_the_sum(run: Import) -> None:
    def combined(second: int | None) -> Any:
        nodes = mesh(30_000)
        nodes[1].meshes = ["scene:SM_rock", "mesh:b", "missing"]
        return fake.InterchangeBaseNodeContainer(*nodes, fake.InterchangeMeshNode("mesh:b", second))

    assert enabled_after(run, combined(30_000)) == {False}
    assert enabled_after(run, combined(None)) == {True}


def enabled_after(
    run: Import, container: Any, *files: str, folder: str = "/Game/Props"
) -> set[bool]:
    run(container, *files, folder=folder)
    return enabled(container)


def test_limits_follow_the_kind_and_the_final_path(run: Import) -> None:
    skeletal = fake.InterchangeSkeletalMeshFactoryNode
    for nodes, folder, expected in (
        (mesh(70_000, "SK_hero", kind=skeletal), "/Game/Characters", True),
        (mesh(90_000, "SK_hero", kind=skeletal), "/Game/Characters", False),
        (mesh(180_000), "/Game/Environments/Landmarks", True),
        (mesh(82_000), "/Game/ThirdParty", True),
        (mesh(82_000), "/MyPlugin/Props", False),
    ):
        container = fake.InterchangeBaseNodeContainer(*nodes)
        assert enabled_after(run, container, folder=folder) == {expected}, folder
    nodes = mesh(180_000)
    nodes[0].sub_path = "Environments/Landmarks"
    container = fake.InterchangeBaseNodeContainer(*nodes)
    assert enabled_after(run, container, folder="/Game/") == {True}


def test_exceptions_use_the_name_that_the_asset_should_get(run: Import) -> None:
    statue = fake.InterchangeBaseNodeContainer(*mesh(74_000, "statue_model_v001"))
    assert enabled_after(run, statue, "D:/work/statue_model_v001.fbx") == {True}
    two = fake.InterchangeBaseNodeContainer(*mesh(74_000, "statue"), *mesh(name="base"))
    assert enabled_after(run, two, "D:/work/props_model_v001.fbx") == {True}
    other = fake.InterchangeBaseNodeContainer(*mesh(74_000, "pillar_model_v001"))
    assert enabled_after(run, other, "D:/work/pillar_model_v001.fbx") == {False}


@pytest.mark.parametrize("mode", ["assign", "check"])
def test_names_are_left_to_the_check_after_creation(run: Import, project: Path, mode: str) -> None:
    # A reimport keeps the name of the existing asset, which is not known at this point.
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace('"assign"', f'"{mode}"'), encoding="utf-8")
    for name in ("rock", "rock-1"):
        container = fake.InterchangeBaseNodeContainer(*mesh(name=name))
        assert run(container, f"{name}.fbx") == []
        assert enabled(container) == {True}
    both = run(fake.InterchangeBaseNodeContainer(*mesh(82_000, "rock-1")), "rock-1.fbx")
    assert ["UIV-P001" in line for _, line in both] == [False, True]


def test_texture_size_comes_from_the_source_file(run: Import, tmp_path: Path) -> None:
    def png(width: int) -> str:
        header = b"IHDR" + struct.pack(">IIBBBBB", width, 64, 8, 2, 0, 0, 0)
        data = b"\x89PNG\r\n\x1a\n\x00\x00\x00\r" + header
        path = tmp_path / f"bark_{width}.png"
        path.write_bytes(data + struct.pack(">I", zlib.crc32(header)))
        return str(path)

    for width, expected in ((4096, True), (8192, False)):
        node = fake.InterchangeTexture2DFactoryNode("t", "T_bark")
        container = fake.InterchangeBaseNodeContainer(node)
        assert enabled_after(run, container, png(width)) == {expected}
    # A mesh file can bring textures that are not the file itself, and two sources are ambiguous.
    several = fake.InterchangeBaseNodeContainer(fake.InterchangeTexture2DFactoryNode("t", "T_b"))
    assert enabled_after(run, several, png(8192), "other.fbx") == {True}
    warning = fake.InterchangeBaseNodeContainer(fake.InterchangeTexture2DFactoryNode("t", "T_b"))
    log = run(warning, png(1000))
    assert enabled(warning) == {True}
    assert [level for level, _ in log] == ["log_warning"] and "UIV-T002" in log[0][1]


def test_disabled_skipped_and_unknown_nodes_are_not_judged(run: Import) -> None:
    for attribute, value in (("enabled", False), ("skipped", True)):
        nodes = mesh(82_000)
        setattr(nodes[0], attribute, value)
        assert run(fake.InterchangeBaseNodeContainer(*nodes)) == []
    profile = fake.InterchangeTextureLightProfileFactoryNode("t", "lamp")
    assert run(fake.InterchangeBaseNodeContainer(profile)) == []


def test_missing_engine_functions_leave_a_measurement_unknown(
    run: Import, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(fake.InterchangeMeshNode, "get_custom_polygon_count")
    container = fake.InterchangeBaseNodeContainer(*mesh(82_000))
    log = run(container)
    assert enabled(container) == {True}
    assert log[0][0] == "log_warning" and "get_custom_polygon_count" in log[0][1]
    nodes = mesh(82_000)
    nodes[0].lods = ["gone"]
    assert run(fake.InterchangeBaseNodeContainer(*nodes)) == []


def test_configuration_errors_stop_the_import(run: Import, project: Path) -> None:
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace("max_triangles", "max_triangels", 1), encoding="utf-8")
    container = fake.InterchangeBaseNodeContainer(*mesh())
    log = run(container)
    assert enabled(container) == {False}
    assert "Import stopped" in log[0][1] and "max_triangels" in log[1][1]
    toml.unlink()
    container = fake.InterchangeBaseNodeContainer(*mesh())
    assert enabled_after(run, container) == {False}


@pytest.mark.parametrize("with_table", [True, False])
def test_settings_of_a_parent_folder_are_refused(
    run: Import, project: Path, with_table: bool
) -> None:
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    if not with_table:
        toml.write_text(text[: text.index("# Every number")], encoding="utf-8")
    module: Any = sys.modules["unreal"]
    game = project / "Game"
    game.mkdir()
    module.Paths.convert_relative_path_to_full = staticmethod(lambda path: f"{game}/")
    container = fake.InterchangeBaseNodeContainer(*mesh())
    log = run(container)
    assert enabled(container) == {False}
    assert "pipeline.toml" in log[1][1] and game.name in log[1][1]


def test_settings_are_read_again_and_no_tool_table_checks_nothing(
    run: Import, project: Path
) -> None:
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace("max_triangles = 50000", "max_triangles = 90000"))
    assert enabled_after(run, fake.InterchangeBaseNodeContainer(*mesh(82_000))) == {True}
    toml.write_text(text[: text.index("# Every number")], encoding="utf-8")
    assert run(fake.InterchangeBaseNodeContainer(*mesh(10**6))) == []


def test_internal_errors_stop_the_import(run: Import, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self: object) -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr(fake.InterchangeFactoryBaseNode, "get_asset_name", broken)
    container = fake.InterchangeBaseNodeContainer(*mesh())
    log = run(container)
    assert enabled(container) == {False}
    text = "\n".join(line for _, line in log)
    assert "Import stopped" in text and "internal error" in text
    assert "Traceback" in text and "boom" in text


def test_an_import_that_cannot_be_stopped_is_reported(
    run: Import, monkeypatch: pytest.MonkeyPatch
) -> None:
    nodes = mesh(82_000)
    nodes[0].stuck = True
    container = fake.InterchangeBaseNodeContainer(*nodes)
    log = run(container)
    assert nodes[0].is_enabled()
    assert "could not be stopped" in log[0][1] and "Import stopped" not in log[0][1]
    assert not nodes[4].is_enabled()  # the others are still disabled

    def refuse(self: object, is_enabled: bool) -> bool:
        raise RuntimeError("read-only")

    nodes = mesh(82_000)
    monkeypatch.setattr(fake.InterchangeActorFactoryNode, "set_enabled", refuse)
    log = run(fake.InterchangeBaseNodeContainer(*nodes))
    assert "could not be stopped" in log[0][1]
    assert not nodes[0].is_enabled()

    def broken(self: object, class_node: type) -> list[str]:
        raise RuntimeError("no nodes")

    monkeypatch.setattr(fake.InterchangeBaseNodeContainer, "get_nodes", broken)
    log = run(fake.InterchangeBaseNodeContainer(*mesh()))
    assert "could not be stopped" in log[0][1]


def test_report_failure_does_not_change_the_result(run: Import, project: Path) -> None:
    (project / "Saved").write_text("in the way", encoding="utf-8")
    container = fake.InterchangeBaseNodeContainer(*mesh(82_000))
    log = run(container)
    assert enabled(container) == {False}
    assert log[-1][0] == "log_warning" and "report" in log[-1][1]


def test_several_sources_and_empty_meshes_leave_values_unknown(run: Import) -> None:
    nodes = mesh(82_000)
    nodes[0].lods, nodes[0].slots = [], {}
    container = fake.InterchangeBaseNodeContainer(*nodes)
    assert run(container, "a.fbx", "b.fbx") == []
    assert enabled(container) == {True}


def test_disable_switch(run: Import, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", "1")
    container = fake.InterchangeBaseNodeContainer(*mesh(82_000))
    log = run(container)
    assert enabled(container) == {True}
    assert log[0][0] == "log_warning" and "disabled" in log[0][1]
