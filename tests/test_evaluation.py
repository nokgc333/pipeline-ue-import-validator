"""Judge whole assets with settings read from real project files."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from importlib.resources import files
from pathlib import Path
from time import perf_counter

import pytest
from pipeline_init.config.project import ConfigError

from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Outcome,
    Severity,
    Stage,
    Verdict,
)
from pipeline_ue_import_validator.evaluation import Configuration, evaluate, load_configuration
from pipeline_ue_import_validator.settings import SettingsError

HEADER = """
[pipeline]
schema_version = "1.0"
[project]
name = "sample"
ruleset = "custom"
ruleset_version = "0.4.0"
ruleset_file = "rules.toml"
"""
TOOL = '[tool.ue-import-validator]\nconfig_version = "1.0"\n'
LIMITS = """
[tool.ue-import-validator.static_mesh]
max_triangles = 100
min_lods = 2
require_collision = true
max_material_slots = 1
max_size_cm = 10
[tool.ue-import-validator.texture]
max_size = 64
power_of_two = true
"""
NAMING = "[tool.ue-import-validator.naming]\n"
UNREAL = {
    "format": "pipeline-init-unreal",
    "version": "1.0",
    "content_root": "Content",
    "asset_prefixes": {"static_mesh": "SM_", "texture": "T_"},
}
Configure = Callable[..., Configuration]
GOOD_MESH = AssetFacts(
    kind=AssetKind.STATIC_MESH,
    stage=Stage.POST_CREATION,
    name="SM_tree",
    path="Content/Props/SM_tree.uasset",
    size_cm=(1.0, 2.0, 3.0),
    triangles=100,
    lods=2,
    nanite=False,
    simple_collisions=1,
    complex_as_simple=False,
    material_slots=1,
)
BAD_MESH = replace(
    GOOD_MESH,
    name="tree-",
    path="Content/Props/tree-.uasset",
    size_cm=(1.0, 2.0, 30.0),
    triangles=101,
    lods=1,
    nanite=False,
    simple_collisions=0,
    material_slots=2,
)
MESH_RULES = ["UIV-C001", "UIV-L001", "UIV-M001", "UIV-N001", "UIV-N002", "UIV-P001", "UIV-S001"]


def ids(verdict_findings: tuple[object, ...]) -> list[str]:
    return [getattr(finding, "rule_id", "") for finding in verdict_findings]


@pytest.fixture
def configure(tmp_path: Path) -> Configure:
    def build(tool: str = "", rules: str | None = None) -> Configuration:
        bundled = files("pipeline_init").joinpath("rulesets/game-ue.toml")
        text = bundled.read_text(encoding="utf-8").replace('name = "game-ue"', 'name = "custom"')
        (tmp_path / "rules.toml").write_text(rules or text, encoding="utf-8")
        (tmp_path / "pipeline.toml").write_text(HEADER + TOOL + tool, encoding="utf-8")
        (tmp_path / "Config").mkdir(exist_ok=True)
        unreal = tmp_path / "Config" / "pipeline-init-unreal.json"
        unreal.write_text(json.dumps(UNREAL), encoding="utf-8")
        configuration = load_configuration(tmp_path)
        assert configuration is not None
        return configuration

    return build


def test_all_rules_run_and_equality_passes(configure: Configure) -> None:
    configuration = configure(LIMITS + NAMING)
    good = evaluate(GOOD_MESH, configuration)
    assert (good.findings, good.undetermined, good.outcome) == ((), (), Outcome.PASS)
    bad = evaluate(BAD_MESH, configuration)
    assert ids(bad.findings) == MESH_RULES
    assert (bad.undetermined, bad.outcome) == ((), Outcome.BLOCK)

    texture = AssetFacts(
        kind=AssetKind.TEXTURE,
        stage=Stage.PRE_CREATION,
        name="T_bark",
        path="Content/T_bark.uasset",
        size_px=(65, 64),
    )
    verdict = evaluate(texture, configuration)
    assert [(finding.rule_id, finding.severity) for finding in verdict.findings] == [
        ("UIV-T001", Severity.ERROR),
        ("UIV-T002", Severity.WARNING),
    ]


def test_nothing_is_checked_until_it_is_configured(configure: Configure) -> None:
    for facts in (BAD_MESH, replace(BAD_MESH, triangles=None, size_cm=None)):
        verdict = evaluate(facts, configure())
        assert (verdict.findings, verdict.undetermined) == ((), ())
    named = evaluate(BAD_MESH, configure(NAMING))
    assert ids(named.findings) == ["UIV-N001", "UIV-N002"]
    limited = evaluate(BAD_MESH, configure(LIMITS))
    assert ids(limited.findings) == [rule for rule in MESH_RULES if "-N" not in rule]
    material = replace(BAD_MESH, kind=AssetKind.MATERIAL)
    assert evaluate(material, configure(LIMITS + NAMING)).outcome is Outcome.PASS


@pytest.mark.parametrize(
    ("source", "suggestion"),
    [
        ("D:/work/oak_model_v003.fbx", "SM_oak"),
        ("oak_model_v003.fbx", "SM_oak"),
        ("D:/work/Oak final.fbx", "SM_tree"),
        ("", "SM_tree"),
        ("D:/work/\udc82_model_v003.fbx", "SM_tree"),
        ("D:/work/\0.fbx", "SM_tree"),
        (None, "SM_tree"),
    ],
)
def test_suggestion_prefers_the_asset_token_of_the_source_name(
    configure: Configure, source: str | None, suggestion: str
) -> None:
    facts = replace(GOOD_MESH, name="tree", source=source)
    (finding,) = evaluate(facts, configure(NAMING)).findings
    assert (finding.rule_id, finding.suggestion) == ("UIV-N001", suggestion)


@pytest.mark.parametrize("change", [("file = ", "other = "), ("{asset}", "{name}")])
def test_rulesets_without_a_usable_template_fall_back(
    configure: Configure, change: tuple[str, str]
) -> None:
    bundled = files("pipeline_init").joinpath("rulesets/game-ue.toml").read_text(encoding="utf-8")
    rules = bundled.replace('name = "game-ue"', 'name = "custom"').replace(*change)
    rules = rules.replace("[tokens.asset]", "[tokens.name]") if "{name}" in rules else rules
    facts = replace(GOOD_MESH, name="tree", source="oak_model_v003.fbx")
    (finding,) = evaluate(facts, configure(NAMING, rules)).findings
    assert finding.suggestion == "SM_tree"


UNKNOWN = replace(GOOD_MESH, size_cm=None, lods=None, triangles=99)


def test_unknown_before_creation_is_deferred(configure: Configure) -> None:
    verdict = evaluate(replace(UNKNOWN, stage=Stage.PRE_CREATION), configure(LIMITS))
    assert (verdict.findings, verdict.undetermined) == ((), ("UIV-L001", "UIV-S001"))
    assert verdict.outcome is Outcome.UNDETERMINED


@pytest.mark.parametrize(
    ("option", "severity", "outcome"),
    [
        ("", Severity.ERROR, Outcome.BLOCK),
        ('on_unknown = "error"\n', Severity.ERROR, Outcome.BLOCK),
        ('on_unknown = "warning"\n', Severity.WARNING, Outcome.UNDETERMINED),
    ],
)
def test_unknown_after_creation_is_reported_and_never_passes(
    configure: Configure, option: str, severity: Severity, outcome: Outcome
) -> None:
    verdict = evaluate(UNKNOWN, configure(option + LIMITS))
    assert [
        (finding.rule_id, finding.severity, finding.path, finding.measured, finding.limit)
        for finding in verdict.findings
    ] == [
        ("UIV-X002", severity, UNKNOWN.path, None, "UIV-L001"),
        ("UIV-X002", severity, UNKNOWN.path, None, "UIV-S001"),
    ]
    assert (verdict.undetermined, verdict.outcome) == (("UIV-L001", "UIV-S001"), outcome)


def test_severities_overrides_and_exclusions_apply(configure: Configure) -> None:
    severities = '[tool.ue-import-validator.severity]\n"UIV-P001" = "warning"\n'
    override = (
        '[[tool.ue-import-validator.overrides]]\npath = "Content/Props/**"\n'
        "[tool.ue-import-validator.overrides.static_mesh]\n"
    )
    facts = replace(GOOD_MESH, triangles=101)
    (warned,) = evaluate(facts, configure(LIMITS + severities)).findings
    assert (warned.rule_id, warned.severity) == ("UIV-P001", Severity.WARNING)
    raised = configure(LIMITS + override + "max_triangles = 101\n")
    assert evaluate(facts, raised).outcome is Outcome.PASS
    assert evaluate(replace(facts, path="Content/x.uasset"), raised).outcome is Outcome.BLOCK

    conflict = LIMITS + override + "min_size_cm = 11\n"
    with pytest.raises(SettingsError, match="min_size_cm"):
        evaluate(facts, configure(conflict))
    excluded = configure('exclude = ["Content/Props/**"]\n' + conflict)
    assert evaluate(BAD_MESH, excluded).outcome is Outcome.PASS


def test_loading_needs_every_file_but_only_with_a_tool_table(
    configure: Configure, tmp_path: Path
) -> None:
    configure()
    nested = tmp_path / "Content" / "Props"
    nested.mkdir(parents=True)
    found = load_configuration(nested)
    assert found is not None and found.project.root == tmp_path.resolve()

    (tmp_path / "Config" / "pipeline-init-unreal.json").unlink()
    with pytest.raises(SettingsError, match="add-missing"):
        load_configuration(tmp_path)
    (tmp_path / "pipeline.toml").write_text(HEADER, encoding="utf-8")
    assert load_configuration(tmp_path) is None
    (tmp_path / "pipeline.toml").write_text("[", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_configuration(tmp_path)


def test_judging_and_loading_stay_within_their_time_limits(
    configure: Configure, tmp_path: Path
) -> None:
    overrides = "".join(
        f'[[tool.ue-import-validator.overrides]]\npath = "Content/**/F{index}*/**"\n'
        f"[tool.ue-import-validator.overrides.static_mesh]\nmax_triangles = {index}\n"
        for index in range(100)
    )
    configuration = configure(LIMITS + NAMING + overrides)

    def fastest(action: Callable[[], object], repeat: int) -> float:
        """Return milliseconds; the fastest run is the least disturbed by a busy machine."""
        times = []
        for _ in range(repeat):
            start = perf_counter()
            action()
            times.append(perf_counter() - start)
        return min(times) * 1000

    facts = replace(BAD_MESH, source="tree_model_v003.fbx")  # the slowest path parses this name
    assert fastest(lambda: evaluate(facts, configuration), 50) <= 10  # NFR-001
    assert fastest(lambda: load_configuration(tmp_path), 5) <= 100  # NFR-002


def exception(rule: str, path: str = "Content/Props/*", more: str = "") -> str:
    return f'[[tool.ue-import-validator.exceptions]]\npath = "{path}"\nrule = "{rule}"\n' + (
        more or 'reason = "opening scene"\napprover = "lead"\n'
    )


def test_exception_removes_only_its_rule_at_its_path(configure: Configure) -> None:
    configuration = configure(LIMITS + NAMING + exception("UIV-P001") + exception("UIV-N002"))
    expected = [rule for rule in MESH_RULES if rule not in ("UIV-P001", "UIV-N002")]
    assert ids(evaluate(BAD_MESH, configuration).findings) == expected
    elsewhere = replace(BAD_MESH, path="Content/Other/tree-.uasset")
    assert ids(evaluate(elsewhere, configuration).findings) == MESH_RULES
    alone = replace(GOOD_MESH, triangles=101)
    assert evaluate(alone, configuration).outcome is Outcome.PASS


def test_exception_works_until_the_end_of_its_last_day(configure: Configure) -> None:
    dated = 'reason = "r"\napprover = "a"\nexpires = 2027-03-31\n'
    configuration = configure(LIMITS + exception("UIV-P001", more=dated))
    facts = replace(GOOD_MESH, triangles=101)
    for today, outcome in (
        (date(2027, 3, 31), Outcome.PASS),
        (date(2027, 4, 1), Outcome.BLOCK),
    ):
        assert evaluate(facts, replace(configuration, today=today)).outcome is outcome


@pytest.mark.parametrize(
    ("more", "missing"),
    [
        ('approver = "a"\n', "exceptions[0].reason"),
        ('reason = "r"\napprover = " "\n', "exceptions[0].approver"),
        ('reason = "r"\napprover = "\\u200B"\n', "exceptions[0].approver"),
        ('reason = "-"\napprover = "担当"\n', "exceptions[0].reason"),
        ("expires = 2000-01-01\n", "exceptions[0].reason, exceptions[0].approver"),
    ],
)
def test_incomplete_exception_has_no_effect_and_is_reported(
    configure: Configure, more: str, missing: str
) -> None:
    tool = LIMITS + exception("UIV-P001", more=more)
    configuration = configure(tool)
    verdict = evaluate(replace(GOOD_MESH, triangles=101), configuration)
    assert ids(verdict.findings) == ["UIV-P001", "UIV-X001"]
    reported = verdict.findings[1]
    assert (reported.severity, reported.measured, reported.limit, reported.path) == (
        Severity.WARNING,
        missing,
        "UIV-P001",
        GOOD_MESH.path,
    )
    # It is reported before the limit is broken, but only for assets that it names.
    warned = evaluate(GOOD_MESH, configuration)
    assert (ids(warned.findings), warned.outcome) == (["UIV-X001"], Outcome.PASS)
    assert evaluate(replace(GOOD_MESH, path="Content/x.uasset"), configuration).findings == ()
    strict = '[tool.ue-import-validator.severity]\n"UIV-X001" = "error"\n'
    assert evaluate(GOOD_MESH, configure(tool + strict)).outcome is Outcome.BLOCK


def test_unchecked_assets_get_no_exception_warning(configure: Configure) -> None:
    strict = '[tool.ue-import-validator.severity]\n"UIV-X001" = "error"\n'
    incomplete = exception("UIV-P001", path="Content/**", more='reason = "r"\n')
    material = replace(GOOD_MESH, kind=AssetKind.MATERIAL)
    assert evaluate(material, configure(LIMITS + incomplete + strict)) == Verdict()
    assert evaluate(GOOD_MESH, configure(incomplete + strict)) == Verdict()


def test_exception_never_hides_an_unknown_measurement(configure: Configure) -> None:
    configuration = configure(LIMITS + exception("UIV-L001") + exception("UIV-S001"))
    verdict = evaluate(UNKNOWN, configuration)
    assert [finding.limit for finding in verdict.findings] == ["UIV-L001", "UIV-S001"]
    assert verdict.outcome is Outcome.BLOCK


def test_today_is_the_local_date_of_loading(configure: Configure) -> None:
    before = date.today()
    assert before <= configure().today <= date.today()
