"""Pin what stays compatible in 1.x (docs/design.md, Interface stability).

Removing or changing a pinned item needs a major release. An allowed addition needs a deliberate
update of this test. The shape of the results is pinned in test_report.py.
"""

import argparse
import inspect
from collections.abc import Callable
from dataclasses import MISSING, fields
from datetime import date
from enum import StrEnum
from pathlib import Path

import pytest
from pipeline_init import load

from pipeline_ue_import_validator import __version__, core, evaluation, project_setup, settings
from pipeline_ue_import_validator import facts as facts_file
from pipeline_ue_import_validator.cli import ExitCode, _parser
from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Finding,
    Limits,
    Outcome,
    Severity,
    Stage,
    Verdict,
)
from pipeline_ue_import_validator.evaluation import evaluate, load_configuration
from pipeline_ue_import_validator.report import FOLDER
from pipeline_ue_import_validator.resolution import apply_exceptions
from pipeline_ue_import_validator.settings import Settings, load_settings

ROOT = Path(__file__).resolve().parents[1]
MESH_KEYS = {
    "min_size_cm",
    "max_size_cm",
    "max_triangles",
    "nanite_max_triangles",
    "min_lods",
    "lod_required_above_triangles",
    "max_material_slots",
}
PROJECT = (ROOT / "examples/pipeline.toml").read_text("utf-8").partition("[tool.")[0]
EVERY_KEY = """
[tool.ue-import-validator]
config_version = "1.0"
on_unknown = "warning"
exclude = ["Content/ThirdParty/**"]
[tool.ue-import-validator.severity]
"UIV-N001" = "error"
"UIV-N002" = "error"
"UIV-S001" = "error"
"UIV-P001" = "error"
"UIV-L001" = "error"
"UIV-C001" = "error"
"UIV-T001" = "error"
"UIV-T002" = "error"
"UIV-M001" = "error"
"UIV-X001" = "error"
[tool.ue-import-validator.naming]
new_asset = "check"
[tool.ue-import-validator.static_mesh]
min_size_cm = 1.0
max_size_cm = 2
max_triangles = 1
nanite_max_triangles = 1
min_lods = 1
lod_required_above_triangles = 1
max_material_slots = 1
require_collision = true
allow_complex_as_simple = true
[tool.ue-import-validator.skeletal_mesh]
min_size_cm = 1.0
max_size_cm = 2
max_triangles = 1
nanite_max_triangles = 1
min_lods = 1
lod_required_above_triangles = 1
max_material_slots = 1
[tool.ue-import-validator.texture]
max_size = 1
power_of_two = true
[[tool.ue-import-validator.overrides]]
path = "Content/A/**"
[tool.ue-import-validator.overrides.static_mesh]
max_triangles = 2
[tool.ue-import-validator.overrides.skeletal_mesh]
max_triangles = 2
[tool.ue-import-validator.overrides.texture]
max_size = 2
[[tool.ue-import-validator.exceptions]]
path = "Content/A/SM_a.uasset"
rule = "UIV-P001"
reason = "a"
approver = "b"
expires = 2027-03-31
"""


LIMITS = [
    "min_size_cm",
    "max_size_cm",
    "max_triangles",
    "nanite_max_triangles",
    "min_lods",
    "lod_required_above_triangles",
    "require_collision",
    "allow_complex_as_simple",
    "max_material_slots",
    "max_texture_size",
    "require_power_of_two",
]


def read(folder: Path, tool: str) -> Settings:
    (folder / "pipeline.toml").write_text(PROJECT + tool, encoding="utf-8")
    result = load_settings(load(folder))
    assert result is not None
    return result


def test_every_settings_key_is_still_accepted(tmp_path: Path) -> None:
    result = read(tmp_path, EVERY_KEY)
    assert result.on_unknown is Severity.WARNING
    assert result.new_asset == "check"
    assert len(result.severity) == 10
    assert len(result.overrides[0].limits) == 3
    assert result.exceptions[0].expires is not None


def test_no_settings_key_was_added_unnoticed() -> None:
    assert {
        "config_version",
        "on_unknown",
        "exclude",
        "severity",
        "naming",
        "overrides",
        "exceptions",
    } == settings._ROOT_KEYS
    assert {kind: set(keys) for kind, keys in settings._FIELDS.items()} == {
        "static_mesh": MESH_KEYS | {"require_collision", "allow_complex_as_simple"},
        "skeletal_mesh": MESH_KEYS,
        "texture": {"max_size", "power_of_two"},
    }


def test_defaults_of_the_settings(tmp_path: Path) -> None:
    result = read(tmp_path, '[tool.ue-import-validator]\nconfig_version = "1.0"\n')
    assert result.on_unknown is Severity.ERROR
    assert result.new_asset is None
    assert (result.exclude, result.overrides, result.exceptions) == ((), (), ())
    assert (dict(result.limits), dict(result.severity)) == ({}, {})
    assert {name for name in LIMITS if getattr(Limits(), name) is not None} == {
        "require_collision",
        "allow_complex_as_simple",
        "require_power_of_two",
    }
    named = read(
        tmp_path,
        '[tool.ue-import-validator]\nconfig_version = "1.0"\n[tool.ue-import-validator.naming]\n',
    )
    assert named.new_asset == "assign"


def test_rule_ids_and_default_severities() -> None:
    assert {"UIV-X002", *settings._RULES} == {
        "UIV-N001",
        "UIV-N002",
        "UIV-S001",
        "UIV-P001",
        "UIV-L001",
        "UIV-C001",
        "UIV-T001",
        "UIV-T002",
        "UIV-M001",
        "UIV-X001",
        "UIV-X002",
    }
    assert settings._RULES - {"UIV-X001"} == settings._EXCEPTABLE
    configuration = load_configuration(ROOT / "examples")
    assert configuration is not None
    configured = configuration.settings.severity
    found = {
        finding.rule_id: finding.severity.value
        for facts in facts_file.load_facts(ROOT / "examples/violations.json")
        for finding in evaluate(facts, configuration).findings
        if finding.rule_id not in configured
    }
    assert found == {
        **dict.fromkeys(
            ("UIV-N001", "UIV-N002", "UIV-S001", "UIV-P001", "UIV-L001", "UIV-C001"), "error"
        ),
        **dict.fromkeys(("UIV-T001", "UIV-M001", "UIV-X002"), "error"),
        "UIV-T002": "warning",
    }


def test_an_incomplete_exception_is_a_warning_by_default(tmp_path: Path) -> None:
    result = read(
        tmp_path,
        '[tool.ue-import-validator]\nconfig_version = "1.0"\n'
        '[[tool.ue-import-validator.exceptions]]\npath = "Content/**"\nrule = "UIV-P001"\n',
    )
    verdict = apply_exceptions(Verdict(), result, "Content/SM_a.uasset", date(2026, 1, 1))
    assert [(item.rule_id, item.severity.value) for item in verdict.findings] == [
        ("UIV-X001", "warning")
    ]


def test_facts_file() -> None:
    assert facts_file._FORMAT == "ue-import-facts"
    required = {field.name for field in fields(AssetFacts) if field.default is MISSING}
    assert required == {"kind", "stage", "name", "path"}
    assert {field.name for field in fields(AssetFacts)} - required == {
        "source",
        "size_cm",
        "triangles",
        "polygons",
        "lods",
        "nanite",
        "simple_collisions",
        "complex_as_simple",
        "material_slots",
        "size_px",
    }


def test_exit_codes() -> None:
    assert {code.name: int(code) for code in ExitCode} == {
        "PASS": 0,
        "VIOLATION": 1,
        "USAGE": 2,
        "CONFIGURATION": 3,
        "INTERNAL": 5,
        "NOT_CHECKED": 6,
    }


def test_commands_and_options() -> None:
    parser = _parser()
    commands = next(
        action.choices
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    engine = {"--editor", "--project", "--timeout"}
    assert {
        name: {
            option
            for action in command._actions
            for option in action.option_strings or [action.dest]
        }
        - {"-h", "--help"}
        for name, command in commands.items()
    } == {
        "config": {"project"},
        "check-facts": {"file", "--project"},
        "check-assets": {"files", "--staged", *engine},
        "setup": {"--write", "--remove", *engine},
    }
    assert "--version" in parser._option_string_actions


def test_names_that_projects_keep() -> None:
    assert FOLDER == "Saved/PipelineReports/ue-import-validator"
    assert settings.DISABLE_VARIABLE == "PIPELINE_UE_IMPORT_VALIDATOR_DISABLE"
    assert project_setup.PIPELINE == (
        "/Game/PipelineUeImportValidator/ImportValidator.ImportValidator"
    )
    plugin = ROOT / "plugin/PipelineUeImportValidator/PipelineUeImportValidator.uplugin"
    assert plugin.is_file()
    adapter = ROOT / "src/pipeline_ue_import_validator/unreal_adapter"
    assert "\nclass ImportValidatorPipeline(" in (adapter / "pipeline.py").read_text("utf-8")
    assert "\ndef diagnose() -> bool:" in (adapter / "diagnosis.py").read_text("utf-8")


def test_public_names_of_the_core() -> None:
    assert core.__all__ == [
        "AssetFacts",
        "AssetKind",
        "Finding",
        "Limits",
        "Outcome",
        "Severity",
        "Stage",
        "Verdict",
        "check_collision",
        "check_lods",
        "check_material_slots",
        "check_name",
        "check_power_of_two",
        "check_size",
        "check_texture_size",
        "check_triangles",
        "plan_name",
        "propose_name",
    ]
    assert __version__


@pytest.mark.parametrize(
    ("enumeration", "values"),
    [
        (AssetKind, ["static_mesh", "skeletal_mesh", "texture", "material", "material_instance"]),
        (Stage, ["pre_creation", "post_creation"]),
        (Severity, ["error", "warning"]),
        (Outcome, ["pass", "block", "undetermined"]),
    ],
)
def test_values(enumeration: type[StrEnum], values: list[str]) -> None:
    """A new asset kind must stay unchecked, by its name too, until a project asks for it."""
    assert [item.value for item in enumeration] == values
    assert [item.name for item in enumeration] == [value.upper() for value in values]


def test_fields_of_the_core() -> None:
    assert [field.name for field in fields(Limits)] == LIMITS
    assert [(field.name, field.default is MISSING) for field in fields(Finding)] == [
        ("rule_id", True),
        ("severity", True),
        ("path", True),
        ("measured", True),
        ("limit", True),
        ("suggestion", False),
    ]
    assert str(inspect.signature(Verdict)).startswith("(findings:")
    assert [field.name for field in fields(Verdict)] == ["findings", "undetermined"]
    assert isinstance(Verdict.outcome, property)


@pytest.mark.parametrize(
    ("function", "parameters"),
    [
        *(
            (check, ["facts", "limits"])
            for check in (
                core.check_collision,
                core.check_lods,
                core.check_material_slots,
                core.check_power_of_two,
                core.check_size,
                core.check_texture_size,
                core.check_triangles,
            )
        ),
        (core.check_name, ["facts", "prefixes", "base=None"]),
        (core.plan_name, ["name", "prefix", "base=None"]),
        (core.propose_name, ["prefix", "base"]),
        (evaluation.load_configuration, ["start"]),
        (evaluation.evaluate, ["facts", "configuration"]),
    ],
)
def test_signatures(function: Callable[..., object], parameters: list[str]) -> None:
    found = [
        item.name if item.default is item.empty else f"{item.name}={item.default}"
        for item in inspect.signature(function).parameters.values()
    ]
    assert found == parameters
