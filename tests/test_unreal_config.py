"""Read the shared Unreal JSON from real projects and from broken copies of it."""

import json
import random
import subprocess
import sys
from collections.abc import MutableMapping
from contextlib import suppress
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from types import MappingProxyType
from typing import cast

import pipeline_init
import pytest
from pipeline_init.config.project import ConfigWarning, DccConfig

from pipeline_ue_import_validator.core import check_name
from pipeline_ue_import_validator.core.model import AssetFacts, AssetKind, Stage
from pipeline_ue_import_validator.settings import SettingsError
from pipeline_ue_import_validator.unreal_config import load_unreal_config

PREFIXES = {
    "static_mesh": "SM_",
    "skeletal_mesh": "SK_",
    "texture": "T_",
    "material": "M_",
    "material_instance": "MI_",
}
VALID: dict[str, object] = {
    "format": "pipeline-init-unreal",
    "version": "1.0",
    "content_root": "Content",
    "asset_prefixes": {**PREFIXES, "blueprint": "BP_"},
}


def run_init(folder: Path, *arguments: str) -> None:
    command = [sys.executable, "-I", "-m", "pipeline_init", "init", str(folder), *arguments]
    subprocess.run(command, check=True, capture_output=True, timeout=60)


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("generated") / "sample"
    run_init(folder, "--name", "sample", "--ruleset", "game-ue", "--dcc", "unreal")
    return folder


@pytest.fixture
def project(generated: Path, tmp_path: Path) -> pipeline_init.Project:
    (tmp_path / "Config").mkdir()
    return replace(pipeline_init.load(generated), root=tmp_path)


def json_path(project: pipeline_init.Project) -> Path:
    return project.root / "Config" / "pipeline-init-unreal.json"


def write(project: pipeline_init.Project, data: object) -> None:
    json_path(project).write_text(json.dumps(data), encoding="utf-8")


def with_dcc(project: pipeline_init.Project, **settings: object) -> pipeline_init.Project:
    dcc = {"unreal": DccConfig("unreal", True, settings)}
    return replace(project, config=replace(project.config, dcc=dcc))


def test_file_written_by_pipeline_init_and_restored_as_advised(generated: Path) -> None:
    project = pipeline_init.load(generated)
    config = load_unreal_config(project)
    assert (config.content_root, dict(config.prefixes)) == ("Content", PREFIXES)

    json_path(project).unlink()
    with pytest.raises(SettingsError) as caught:
        load_unreal_config(project)
    assert (caught.value.source, caught.value.location) == (str(json_path(project)), "file")
    assert "enabled = true" in caught.value.reason and "[dcc.unreal]" in caught.value.reason
    assert "pipeline-init init --add-missing" in caught.value.reason

    run_init(generated, "--add-missing")
    assert load_unreal_config(project) == config


def test_prefixes_drive_the_naming_check(project: pipeline_init.Project) -> None:
    write(project, {**VALID, "asset_prefixes": {"static_mesh": "Mesh_"}})
    prefixes = load_unreal_config(project).prefixes

    def suggestions(kind: AssetKind) -> list[str | None]:
        facts = AssetFacts(kind=kind, stage=Stage.POST_CREATION, name="tree", path="Content/tree")
        return [finding.suggestion for finding in check_name(facts, prefixes).findings]

    assert suggestions(AssetKind.STATIC_MESH) == ["Mesh_tree"]
    assert suggestions(AssetKind.TEXTURE) == []


def test_extra_keys_kinds_and_a_byte_order_mark_are_accepted(
    project: pipeline_init.Project,
) -> None:
    data = {**VALID, "later": [1], "asset_prefixes": {**PREFIXES, "sound": None}}
    json_path(project).write_text(json.dumps(data), encoding="utf-8-sig")
    assert dict(load_unreal_config(project).prefixes) == PREFIXES


def test_result_is_immutable(project: pipeline_init.Project) -> None:
    write(project, VALID)
    config = load_unreal_config(project)
    with pytest.raises(FrozenInstanceError):
        config.content_root = "Other"  # type: ignore[misc]
    with pytest.raises(TypeError):
        cast(MutableMapping[str, str], config.prefixes)["texture"] = "X_"


def test_project_content_root_wins(project: pipeline_init.Project) -> None:
    write(project, VALID)
    assert load_unreal_config(with_dcc(project)).content_root == "Content"
    chosen = with_dcc(project, content_root="unreal/Content")
    assert load_unreal_config(chosen).content_root == "unreal/Content"
    config = replace(project.config, dcc=MappingProxyType({}))
    assert load_unreal_config(replace(project, config=config)).content_root == "Content"


@pytest.mark.parametrize("value", ["", "/Content", "../Content", "Content/", "C:/Content", 1, None])
def test_bad_content_root_names_its_own_file(project: pipeline_init.Project, value: object) -> None:
    write(project, VALID)
    with pytest.raises(SettingsError, match="project-relative") as caught:
        load_unreal_config(with_dcc(project, content_root=value))
    assert caught.value.source == str(project.root / "pipeline.toml")
    assert caught.value.location == "dcc.unreal.content_root"

    write(project, {**VALID, "content_root": value})
    with pytest.raises(SettingsError, match="project-relative") as caught:
        load_unreal_config(project)
    assert (caught.value.source, caught.value.location) == (
        str(json_path(project)),
        "content_root",
    )


@pytest.mark.parametrize(
    ("change", "location", "reason"),
    [
        ({"format": "pipeline-init-blender"}, "format", "pipeline-init-unreal"),
        ({"format": None}, "format", "pipeline-init-unreal"),
        ({"version": "2.0"}, "version", "major 1"),
        ({"version": "0.9"}, "version", "major 1"),
        ({"version": 1.0}, "version", "major.minor"),
        ({"version": "1"}, "version", "major.minor"),
        ({"version": "\uff11.0"}, "version", "major.minor"),
        ({"version": "1.0\n"}, "version", "major.minor"),
        ({"asset_prefixes": ["SM_"]}, "asset_prefixes", "table"),
        ({"asset_prefixes": None}, "asset_prefixes", "table"),
        ({"asset_prefixes": {"texture": ""}}, "asset_prefixes.texture", "1-64"),
        ({"asset_prefixes": {"texture": "T-"}}, "asset_prefixes.texture", "1-64"),
        ({"asset_prefixes": {"texture": "\uff34_"}}, "asset_prefixes.texture", "1-64"),
        ({"asset_prefixes": {"texture": "T_\n"}}, "asset_prefixes.texture", "1-64"),
        ({"asset_prefixes": {"texture": "T" * 65}}, "asset_prefixes.texture", "1-64"),
        ({"asset_prefixes": {"texture": None}}, "asset_prefixes.texture", "1-64"),
    ],
)
def test_wrong_values_are_located(
    project: pipeline_init.Project, change: dict[str, object], location: str, reason: str
) -> None:
    write(project, {**VALID, **change})
    with pytest.raises(SettingsError) as caught:
        load_unreal_config(project)
    assert (caught.value.source, caught.value.location) == (str(json_path(project)), location)
    assert reason in caught.value.reason


@pytest.mark.parametrize("key", VALID)
def test_every_key_is_required(project: pipeline_init.Project, key: str) -> None:
    write(project, {name: value for name, value in VALID.items() if name != key})
    with pytest.raises(SettingsError) as caught:
        load_unreal_config(project)
    assert caught.value.location == key


@pytest.mark.parametrize(
    ("content", "location", "reason"),
    [
        (b"", "syntax", "JSON"),
        (b"{", "syntax", "JSON"),
        (b'"\xff"', "syntax", "JSON"),
        (b"[" * 200_000, "syntax", "JSON"),
        (b'{"format": ' + b"9" * 5000 + b"}", "syntax", "JSON"),
        (b'{"version": "1.0", "version": "1.0"}', "syntax", "duplicate key"),
        (b'{"asset_prefixes": {"texture": "T_", "texture": "X_"}}', "syntax", "duplicate key"),
        (b"[]", "document", "table"),
        (b" " * (1024 * 1024 + 1), "file", "1 MiB"),
    ],
    ids=["empty", "cut", "encoding", "depth", "digits", "twice", "nested", "array", "size"],
)
def test_unreadable_content_is_a_settings_error(
    project: pipeline_init.Project, content: bytes, location: str, reason: str
) -> None:
    json_path(project).write_bytes(content)
    with pytest.raises(SettingsError) as caught:
        load_unreal_config(project)
    assert (caught.value.source, caught.value.location) == (str(json_path(project)), location)
    assert reason in caught.value.reason


def test_folder_in_place_of_the_file(project: pipeline_init.Project) -> None:
    json_path(project).mkdir()
    with pytest.raises(SettingsError, match="cannot read") as caught:
        load_unreal_config(project)
    assert caught.value.location == "file"


def test_newer_minor_warns_and_is_read(project: pipeline_init.Project) -> None:
    write(project, {**VALID, "version": "1.7"})
    with pytest.warns(ConfigWarning, match=r"unreal\.json: version: newer minor 1\.7") as caught:
        assert load_unreal_config(project).content_root == "Content"
    assert caught[0].filename == __file__


def test_seeded_mutations_only_raise_settings_errors(project: pipeline_init.Project) -> None:
    rng = random.Random(907)
    values: list[object] = [None, True, -1, 0.5, 10**400, "", "bad", "\ud800", "\0", [], {}, [{}]]
    for _ in range(1500):
        data = {**VALID, rng.choice(list(VALID)): rng.choice(values)}
        if rng.random() < 0.5:
            data["asset_prefixes"] = {rng.choice(list(PREFIXES)): rng.choice(values)}
        write(project, data)
        with suppress(SettingsError):
            load_unreal_config(project)
