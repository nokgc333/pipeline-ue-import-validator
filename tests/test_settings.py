"""Exercise settings through real projects and frozen malformed configuration values."""

import random
import tomllib
from collections.abc import Mapping, MutableMapping
from contextlib import suppress
from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime
from importlib.resources import files
from operator import setitem
from pathlib import Path
from types import MappingProxyType
from typing import cast, get_args, get_type_hints

import pipeline_init
import pytest
from pipeline_init.config.project import ConfigWarning
from pipeline_init.errors import PipelineInitError

from pipeline_ue_import_validator.core.model import AssetKind, Limits, Severity
from pipeline_ue_import_validator.settings import PathException, SettingsError, load_settings

BASE = "tool.ue-import-validator"
DESIGN = Path(__file__).parents[1] / "docs" / "design.md"
MESH = {
    "max_triangles": 0,
    "nanite_max_triangles": 0,
    "min_size_cm": 0,
    "max_size_cm": 0.0,
    "min_lods": 0,
    "lod_required_above_triangles": 0,
    "max_material_slots": 0,
}
TABLES: dict[str, dict[str, int | float | bool]] = {
    "static_mesh": {**MESH, "require_collision": True, "allow_complex_as_simple": False},
    "skeletal_mesh": MESH,
    "texture": {"max_size": 0, "power_of_two": True},
}
RULES = ("N001", "N002", "S001", "P001", "L001", "C001", "T001", "T002", "M001", "X001")


@pytest.fixture
def project(tmp_path: Path) -> pipeline_init.Project:
    ruleset = files("pipeline_init").joinpath("rulesets/game-ue.toml").read_text(encoding="utf-8")
    version = tomllib.loads(ruleset)["ruleset"]["version"]
    (tmp_path / "pipeline.toml").write_text(
        '[pipeline]\nschema_version = "1.0"\n[project]\nname = "game-ue"\n'
        f'ruleset = "game-ue"\nruleset_version = "{version}"\n',
        encoding="utf-8",
    )
    return pipeline_init.load(tmp_path)


def configured(project: pipeline_init.Project, data: Mapping[str, object]) -> pipeline_init.Project:
    return replace(project, config=replace(project.config, tools={"ue-import-validator": data}))


def test_absent_minimal_and_example(project: pipeline_init.Project) -> None:
    assert load_settings(project) is None
    minimal = load_settings(configured(project, {"config_version": "1.0"}))
    assert minimal is not None
    assert (minimal.on_unknown, minimal.exclude, minimal.new_asset) == (Severity.ERROR, (), None)
    assert minimal.severity == {} and minimal.limits == {} and minimal.overrides == ()
    assert minimal.exceptions == ()
    design = DESIGN.read_text(encoding="utf-8")
    example = design.split("### IF-002:")[1].split("```toml\n")[1].split("```")[0]
    path = project.root / "pipeline.toml"
    path.write_text(path.read_text(encoding="utf-8") + example, encoding="utf-8")
    settings = load_settings(pipeline_init.load(project.root))
    assert settings is not None
    assert settings.new_asset == "assign" and settings.severity == {"UIV-C001": Severity.WARNING}
    assert settings.exclude == ("Content/ThirdParty/**",)
    assert settings.overrides[0].limits[AssetKind.SKELETAL_MESH] == {"max_triangles": 120000}
    assert settings.exceptions == (
        PathException(
            path="Content/Props/SM_Hero.uasset",
            rule="UIV-P001",
            reason="Hero prop for the opening scene",
            approver="TA lead",
            expires=date(2027, 3, 31),
        ),
    )


@pytest.mark.parametrize("new_asset", ["assign", "check"])
def test_all_keys_and_immutability(project: pipeline_init.Project, new_asset: str) -> None:
    data = {
        "config_version": "1.0",
        "on_unknown": "warning",
        "naming": {"new_asset": new_asset},
        "severity": {f"UIV-{rule}": "warning" for rule in RULES},
        **TABLES,
        "exclude": ["a" * 1024],
        "overrides": [{"path": "a" * 1024, **TABLES}, {"path": "second"}],
    }
    settings = load_settings(configured(project, data))
    assert settings is not None and settings.on_unknown == Severity.WARNING
    assert settings.new_asset == new_asset and len(settings.severity) == len(RULES)
    assert [item.path for item in settings.overrides] == ["a" * 1024, "second"]
    assert settings.limits == {
        AssetKind.STATIC_MESH: TABLES["static_mesh"],
        AssetKind.SKELETAL_MESH: MESH,
        AssetKind.TEXTURE: {"max_texture_size": 0, "require_power_of_two": True},
    }
    hints = get_type_hints(Limits)
    for mapping in (settings.limits, settings.overrides[0].limits):
        assert isinstance(mapping, MappingProxyType)
        for limits in mapping.values():
            assert isinstance(limits, MappingProxyType)
            for key, value in limits.items():
                assert type(value) in (get_args(hints[key]) or (hints[key],)) or (
                    type(value) is int and float in get_args(hints[key])
                )
    assert isinstance(settings.severity, MappingProxyType)
    with pytest.raises(TypeError):
        setitem(cast(MutableMapping[str, Severity], settings.severity), "UIV-N001", Severity.ERROR)
    for obj, attribute in [(settings, "new_asset"), (settings.overrides[0], "path")]:
        with pytest.raises(FrozenInstanceError):
            setattr(obj, attribute, "changed")
    assert not hasattr(settings, "__dict__") and not hasattr(settings.overrides[0], "__dict__")


EXCEPTION: dict[str, object] = {"path": "a", "rule": "UIV-P001"}
BAD_PATHS: list[object] = ["", "a" * 1025, "a\\b", "/a", "a//b", ".", "a/../b", "a/./b", "C:a"]
BAD_PATHS += ["a/C:/b", "a\x00", "a\x7f", "a\x85", "a\ud800", 1]
BAD = [
    ({}, "config_version", "expected"),
    *[
        ({"config_version": v}, "config_version", "expected")
        for v in [None, 1, "1", "1.0.0", "\u0661.0", "1.0000000000", "1000000000.0", "2.0"]
    ],
    ({"typo": 0}, "typo", "unknown"),
    ({"static_mesh.max_triangles": 5}, '"static_mesh.max_triangles"', "unknown"),
    ({"": 1}, '""', "unknown"),
    ({"texture": {'a"b': 1}}, 'texture."a\\"b"', "unknown"),
    ({"exceptions": {}}, "exceptions", "array"),
    ({"exceptions": [0]}, "exceptions[0]", "table"),
    ({"exceptions": [{"rule": "UIV-P001"}]}, "exceptions[0].path", "path"),
    ({"exceptions": [{"path": "a"}]}, "exceptions[0].rule", "one of"),
    ({"exceptions": [EXCEPTION, {**EXCEPTION, "rule": "UIV-X001"}]}, "exceptions[1].rule", "one"),
    ({"exceptions": [{**EXCEPTION, "rule": "UIV-X002"}]}, "exceptions[0].rule", "one of"),
    ({"exceptions": [{**EXCEPTION, "rule": ["UIV-P001"]}]}, "exceptions[0].rule", "one of"),
    ({"exceptions": [{**EXCEPTION, "reason": 1}]}, "exceptions[0].reason", "string"),
    ({"exceptions": [{**EXCEPTION, "approver": "a" * 1025}]}, "exceptions[0].approver", "string"),
    ({"exceptions": [{**EXCEPTION, "expires": "2027-03-31"}]}, "exceptions[0].expires", "date"),
    (
        {"exceptions": [{**EXCEPTION, "expires": datetime(2027, 3, 31)}]},
        "exceptions[0].expires",
        "date",
    ),
    ({"exceptions": [{**EXCEPTION, "expire": date(2027, 3, 31)}]}, "exceptions[0].expire", "unkn"),
    ({"overrides": [{"path": "a", "exceptions": ()}]}, "overrides[0].exceptions", "unknown"),
    ({"on_unknown": "info"}, "on_unknown", "error or warning"),
    ({"severity": {"UIV-X002": "error"}}, "severity.UIV-X002", "on_unknown"),
    ({"severity": {"UIV-Z001": "error"}}, "severity.UIV-Z001", "unknown"),
    ({"severity": {"UIV-N001": 1}}, "severity.UIV-N001", "error or warning"),
    ({"naming": {"new_asset": "rename"}}, "naming.new_asset", "assign or check"),
    ({"naming": {"typo": 1}}, "naming.typo", "unknown"),
    ({"exclude": "a"}, "exclude", "array"),
    ({"overrides": {}}, "overrides", "array"),
    ({"overrides": [0]}, "overrides[0]", "table"),
    ({"overrides": [{}]}, "overrides[0].path", "path"),
    ({"overrides": [{"path": "a", "typo": 1}]}, "overrides[0].typo", "unknown"),
    *[({key: 0}, key, "table") for key in ["severity", "naming", *TABLES]],
    *[({kind: {"typo": 1}}, f"{kind}.typo", "unknown") for kind in TABLES],
    ({"skeletal_mesh": {"require_collision": True}}, "skeletal_mesh.require_collision", "unknown"),
    (
        {"skeletal_mesh": {"allow_complex_as_simple": True}},
        "skeletal_mesh.allow_complex_as_simple",
        "unknown",
    ),
    (
        {"static_mesh": {"min_size_cm": 2, "max_size_cm": 1}},
        "static_mesh.min_size_cm",
        "max_size_cm",
    ),
    *[({"exclude": [p]}, "exclude[0]", "path") for p in BAD_PATHS],
    *[({"overrides": [{"path": p}]}, "overrides[0].path", "path") for p in BAD_PATHS],
    *[
        ({kind: {key: v}}, f"{kind}.{key}", "expected")
        for kind, table in TABLES.items()
        for key, good in table.items()
        for v in (
            [0, "true"]
            if type(good) is bool
            else [True, -1, "0", float("inf"), float("nan"), 2**63]
            + ([] if "size_cm" in key else [0.5])
        )
    ],
    ({"overrides": [{"path": "a", "texture": 0}]}, "overrides[0].texture", "table"),
]


@pytest.mark.parametrize(("data", "location", "reason"), BAD)
def test_rejections(
    project: pipeline_init.Project, data: dict[str, object], location: str, reason: str
) -> None:
    value = data if not data else {"config_version": "1.0", **data}
    with pytest.raises(SettingsError) as caught:
        load_settings(configured(project, value))
    assert isinstance(caught.value, PipelineInitError)
    assert caught.value.source == str(project.root / "pipeline.toml")
    assert caught.value.location == f"{BASE}.{location}"
    assert reason in caught.value.reason


def test_versions_defaults_and_large_sizes(project: pipeline_init.Project) -> None:
    with pytest.warns(ConfigWarning, match="config_version") as caught:
        data = {
            "config_version": "1.999999999",
            "naming": {},
            "static_mesh": {"min_size_cm": 2**63 - 1, "max_size_cm": 1e300, "min_lods": 2**63 - 1},
        }
        settings = load_settings(configured(project, data))
    assert settings is not None and settings.new_asset == "assign"
    assert caught[0].filename == __file__
    with pytest.warns(ConfigWarning), pytest.raises(SettingsError, match="unknown"):
        load_settings(configured(project, {"config_version": "1.1", "unknown": 1}))


def test_seeded_mutations(project: pipeline_init.Project) -> None:
    rng = random.Random(4721)
    values: list[object] = [None, True, -1, 0, 0.5, float("nan"), float("inf"), 10**400]
    values += ["", "bad", [], [0], {}, {"x": 0}, "\ud800"]
    root_keys = ("config_version", "on_unknown", "exclude", "severity", "naming", "overrides")
    cases: list[tuple[str, str | None]] = [(key, None) for key in (*root_keys, *TABLES)]
    cases += [(kind, key) for kind, table in TABLES.items() for key in table]
    cases += [("severity", "UIV-N001"), ("naming", "new_asset")]
    for outer, inner in cases:
        for _ in range(250):
            value = rng.choice(values)
            data = {"config_version": "1.0", outer: value if inner is None else {inner: value}}
            with suppress(SettingsError):
                load_settings(configured(project, data))


@pytest.mark.parametrize("value", [None, 0, "bad", ()])
def test_wrong_root_container(project: pipeline_init.Project, value: object) -> None:
    config = replace(project.config)
    object.__setattr__(config, "tools", MappingProxyType({"ue-import-validator": value}))
    with pytest.raises(SettingsError) as caught:
        load_settings(replace(project, config=config))
    assert (caught.value.source, caught.value.location, caught.value.reason) == (
        str(project.root / "pipeline.toml"),
        BASE,
        "expected a table",
    )
