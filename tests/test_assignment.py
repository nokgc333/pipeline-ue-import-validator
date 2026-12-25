"""Assign names in a fake Unreal Engine. Real engine behavior is not verified here."""

from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import fake_unreal as fake

Engine = tuple[ModuleType, list[tuple[str, str]]]
Import = Callable[..., list[tuple[str, str]]]
DEFAULT = "D:/tree_model_v003.fbx"


def asset(path: str, *sources: str) -> fake.Object:
    files = ",".join(
        f'{{ "RelativeFilename" : "{name}", "Timestamp" : "1", "FileMD5" : "0" }}'
        for name in sources
    )
    return fake.Object(path, tags={"AssetImportData": f"[{files}]"} if sources else {})


def meshes(*names: str) -> fake.InterchangeBaseNodeContainer:
    return fake.InterchangeBaseNodeContainer(
        *(
            fake.InterchangeStaticMeshFactoryNode(f"f{index}", name, [], {"slot": "m"})
            for index, name in enumerate(names)
        )
    )


def names(container: Any) -> list[str]:
    return [node.get_asset_name() for node in container.nodes.values()]


def stopped(container: Any) -> bool:
    states = {node.is_enabled() for node in container.nodes.values()}
    assert len(states) == 1
    return states == {False}


@pytest.fixture
def registry(engine: Engine) -> fake.AssetRegistry:
    found = engine[0].AssetRegistryHelpers.get_asset_registry()
    assert isinstance(found, fake.AssetRegistry)
    return found


@pytest.fixture
def run(engine: Engine) -> Import:
    def call(container: Any, *files: str, folder: str = "/Game/Props") -> list[tuple[str, str]]:
        from pipeline_ue_import_validator.unreal_adapter.pipeline import ImportValidatorPipeline

        engine[1].clear()
        sources = [
            fake.InterchangeSourceData(name) for name in files or ("D:/tree_model_v003.fbx",)
        ]
        ImportValidatorPipeline().scripted_execute_pipeline(container, sources, folder)
        return list(engine[1])

    return call


def check_only(project: Path) -> None:
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace('"assign"', '"check"'), encoding="utf-8")


def test_the_only_mesh_gets_the_name_from_the_ruleset(run: Import) -> None:
    container = meshes("tree_model_v003")
    log = run(container)
    assert names(container) == ["SM_tree"]
    assert log == [("log", "Name for a new asset: tree_model_v003 -> SM_tree")]
    assert not stopped(container)


@pytest.mark.parametrize(
    ("given", "file", "expected"),
    [
        (["SM_oak"], "tree_model_v003.fbx", ["SM_oak"]),
        (["chair"], "chair.fbx", ["SM_chair"]),
        (["trunk", "leaves"], "tree_model_v003.fbx", ["SM_trunk", "SM_leaves"]),
    ],
)
def test_other_names_get_the_prefix(
    run: Import, given: list[str], file: str, expected: list[str]
) -> None:
    container = meshes(*given)
    log = run(container, file)
    assert names(container) == expected
    assert len(log) == sum(a != b for a, b in zip(given, expected, strict=True))


def test_every_kind_gets_its_prefix(run: Import) -> None:
    container = fake.InterchangeBaseNodeContainer(
        *meshes("rock").nodes.values(),
        fake.InterchangeMaterialFactoryNode("m", "stone"),
        fake.InterchangeActorFactoryNode("a", "rock"),
        fake.InterchangeTextureLightProfileFactoryNode("l", "lamp"),
    )
    run(container, "rock.fbx")
    assert names(container) == ["SM_rock", "M_stone", "rock", "lamp"]


@pytest.mark.parametrize("mode", ["assign", "check"])
def test_invalid_characters_stop_a_new_import(run: Import, project: Path, mode: str) -> None:
    if mode == "check":
        check_only(project)
    container = meshes("rock-1" if mode == "assign" else "SM_rock-1")
    log = run(container, "rock-1.fbx")
    assert stopped(container)
    assert "UIV-N002 SM_rock-1" in log[1][1]
    assert names(container) == ["rock-1" if mode == "assign" else "SM_rock-1"]


def test_check_mode_stops_a_wrong_name_and_never_assigns(run: Import, project: Path) -> None:
    check_only(project)
    container = meshes("tree")
    log = run(container)
    assert stopped(container) and names(container) == ["tree"]
    assert "UIV-N001 tree: " in log[1][1] and 'Rename it to "SM_tree"' in log[1][1]


def test_other_errors_stop_the_import_without_assigning(run: Import) -> None:
    container = fake.InterchangeBaseNodeContainer(
        fake.InterchangeStaticMeshFactoryNode("f", "tree", [], {str(i): "m" for i in range(9)})
    )
    log = run(container)
    assert stopped(container) and names(container) == ["tree"]
    assert all("->" not in line for _, line in log)


@pytest.mark.parametrize("other", [("D:/oak.fbx",), ()])
def test_a_name_that_another_asset_has_stops_the_import(
    run: Import, registry: fake.AssetRegistry, other: tuple[str, ...]
) -> None:
    registry.assets = [asset("/Game/Props/sm_Tree", *other)]  # names are not case-sensitive
    container = meshes("tree")
    log = run(container)
    assert stopped(container) and names(container) == ["tree"]
    assert "UIV-N001 SM_tree" in log[1][1] and "already has or gets it" in log[1][1]
    assert not stopped(elsewhere := meshes("tree")) and run(elsewhere, folder="/Game/Other")
    assert names(elsewhere) == ["SM_tree"]


def test_two_assets_of_one_import_cannot_share_a_name(run: Import) -> None:
    container = meshes("SM_tree", "tree")
    log = run(container)
    assert stopped(container) and names(container) == ["SM_tree", "tree"]
    assert sum("UIV-N001" in line for _, line in log) == 1


def test_collision_as_warning_keeps_the_original_name(run: Import, project: Path) -> None:
    toml = project / "pipeline.toml"
    with toml.open("a", encoding="utf-8") as stream:
        stream.write('\n[tool.ue-import-validator.severity]\n"UIV-N001" = "warning"\n')
    container = meshes("SM_tree", "tree")
    log = run(container)
    assert not stopped(container) and names(container) == ["SM_tree", "tree"]
    assert [level for level, _ in log] == ["log_warning"]


@pytest.mark.parametrize("mode", ["assign", "check"])
@pytest.mark.parametrize(
    ("existing", "source"),
    [
        ("/Game/Props/SM_tree", "../work/TREE_model_v003.fbx"),
        ("/Game/Props/SM_old_oak", "../work/tree_model_v003.fbx"),
        ("/Game/Props/SM_tree", "../work/tree_model_v002.fbx"),  # reimport with a new file
        ("/Game/Props/Sub/SM_tree", "../work/tree_model_v003.fbx"),
    ],
)
def test_a_possible_reimport_is_not_stopped_for_its_name(
    run: Import, registry: fake.AssetRegistry, project: Path, mode: str, existing: str, source: str
) -> None:
    if mode == "check":
        check_only(project)
    registry.assets = [asset(existing, source)]
    for name in ("tree", "tree-1"):
        container = meshes(name)
        for node in container.nodes.values():
            assert isinstance(node, fake.InterchangeFactoryBaseNode)
            node.sub_path = "Sub" if "/Sub/" in existing else None
        # The engine passes the folder of the asset for a reimport, and then adds the sub path.
        log = run(container, folder=existing.rpartition("/")[0])
        assert not stopped(container), name
        assert all("reimported" in line for _, line in log)


def test_only_an_asset_from_the_very_same_file_is_replaced(
    run: Import, registry: fake.AssetRegistry, project: Path
) -> None:
    file = project / "Source" / "chair.fbx"
    for stored, folder, expected in (
        (str(file), "/Game/Props", "SM_chair"),
        ("../../Source/chair.fbx", "/Game/Props", "SM_chair"),
        ("../Source/chair.fbx", "/Game/Props", "chair"),
        (str(project / "Other" / "chair.fbx"), "/Game/Props", "chair"),
        ("../../Source/chair.fbx", "/MyPlugin/Props", "chair"),
    ):
        registry.assets = [asset(f"{folder}/SM_chair", stored)]
        container = meshes("chair")
        run(container, str(file), folder=folder)
        assert names(container) == [expected], (stored, folder)
        assert not stopped(container)


def test_folders_that_the_engine_renames_are_not_trusted(
    run: Import, registry: fake.AssetRegistry
) -> None:
    registry.assets = [asset("/Game/Props/My_Folder/SM_tree", "other.fbx")]
    container = meshes("tree")
    for node in container.nodes.values():
        assert isinstance(node, fake.InterchangeFactoryBaseNode)
        node.sub_path = "My Folder"
    run(container)
    assert names(container) == ["tree"] and not stopped(container)


def test_a_name_that_stays_with_another_asset_is_not_assigned(
    run: Import, registry: fake.AssetRegistry, project: Path
) -> None:
    with (project / "pipeline.toml").open("a", encoding="utf-8") as stream:
        stream.write('\n[tool.ue-import-validator.severity]\n"UIV-N001" = "warning"\n')
    registry.assets = [asset("/Game/Props/M_tree", "other.fbx")]
    container = fake.InterchangeBaseNodeContainer(
        *meshes("tree").nodes.values(), fake.InterchangeMaterialFactoryNode("m", "SM_tree")
    )
    run(container)
    assert names(container) == ["tree", "SM_tree"]


def test_a_possible_reimport_never_takes_the_name_of_another_asset(
    run: Import, registry: fake.AssetRegistry
) -> None:
    registry.assets = [
        asset("/Game/Props/SM_oak", "tree_model_v003.fbx"),
        asset("/Game/Props/SM_tree", "other.fbx"),
    ]
    container = meshes("tree")
    assert run(container) == []
    assert not stopped(container) and names(container) == ["tree"]


def test_nothing_is_assigned_while_the_project_is_still_being_read(
    run: Import, registry: fake.AssetRegistry
) -> None:
    registry.loading = True
    container = meshes("tree-1")
    assert run(container) == []
    assert not stopped(container) and names(container) == ["tree-1"]


def test_excluded_assets_and_projects_without_naming_keep_their_names(
    run: Import, project: Path
) -> None:
    container = meshes("tree")
    assert run(container, folder="/Game/ThirdParty") == []
    assert names(container) == ["tree"]
    toml = project / "pipeline.toml"
    text = toml.read_text(encoding="utf-8")
    naming = '[tool.ue-import-validator.naming]\nnew_asset = "assign"\n'
    assert naming in text
    toml.write_text(text.replace(naming, ""), encoding="utf-8")
    assert run(container) == []
    assert names(container) == ["tree"]


def test_a_name_that_cannot_be_assigned_stops_the_import(run: Import) -> None:
    container = meshes("tree")
    for node in container.nodes.values():
        node.__dict__["set_asset_name"] = lambda name: False
    log = run(container)
    assert stopped(container)
    assert "SM_tree" in "\n".join(line for _, line in log)


def allow_invalid_characters(project: Path) -> None:
    with (project / "pipeline.toml").open("a", encoding="utf-8") as stream:
        stream.write('\n[tool.ue-import-validator.severity]\n"UIV-N002" = "warning"\n')


@pytest.mark.parametrize("sources", [("tree_model_v001.fbx",), ("other.fbx",)])
def test_a_name_that_the_engine_rewrites_is_not_assigned(
    run: Import, registry: fake.AssetRegistry, project: Path, sources: tuple[str, ...]
) -> None:
    allow_invalid_characters(project)
    # The engine would turn "SM_oak 1" into "SM_oak_1" and overwrite the unrelated asset.
    registry.assets = [
        asset("/Game/Props/SM_oak_1", "oak.fbx"),
        asset("/Game/Props/SM_leaf_old", *sources),
    ]
    container = meshes("oak 1", "leaf")
    log = run(container)
    assert not stopped(container) and names(container) == ["oak 1", "SM_leaf"]
    assert all("oak 1 ->" not in line for _, line in log)


def test_names_are_compared_as_the_engine_writes_them(run: Import, project: Path) -> None:
    allow_invalid_characters(project)
    container = meshes("SM_oak 1", "oak_1")
    log = run(container)
    assert stopped(container) and names(container) == ["SM_oak 1", "oak_1"]
    assert any("UIV-N001 SM_oak_1" in line for _, line in log)


def test_a_stopped_reimport_leaves_the_existing_asset_alone(
    run: Import, registry: fake.AssetRegistry
) -> None:
    existing = asset("/Game/Props/SM_tree", DEFAULT)
    before = deepcopy(vars(existing))
    registry.assets = [existing]
    container = fake.InterchangeBaseNodeContainer(
        fake.InterchangeStaticMeshFactoryNode("f", "tree", [], {f"s{n}": "m" for n in range(5)})
    )
    log = run(container, DEFAULT)
    assert any("UIV-M001" in line for _, line in log)
    assert stopped(container)
    assert names(container) == ["tree"]
    assert registry.assets == [existing]
    assert vars(existing) == before
