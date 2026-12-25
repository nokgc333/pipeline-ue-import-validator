"""Every finding must say what is wrong, the measurement, the limit and the remedy."""

import sys
from dataclasses import replace

import pytest

from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Finding,
    Limits,
    Severity,
    Stage,
    check_collision,
    check_lods,
    check_material_slots,
    check_name,
    check_power_of_two,
    check_size,
    check_texture_size,
    check_triangles,
)
from pipeline_ue_import_validator.messages import (
    _windows_language,
    describe,
    format_line,
    resolve_language,
)

FACTS = AssetFacts(
    kind=AssetKind.STATIC_MESH,
    stage=Stage.POST_CREATION,
    name="tree",
    path="Content/Props/tree.uasset",
)


def only(findings: tuple[Finding, ...]) -> Finding:
    (finding,) = findings
    return finding


def unknown(rule_id: str) -> Finding:
    return Finding(
        rule_id="UIV-X002", severity=Severity.ERROR, path=FACTS.path, measured=None, limit=rule_id
    )


LIMITS = Limits(
    min_size_cm=1,
    max_size_cm=5000,
    max_triangles=50_000,
    min_lods=3,
    require_collision=True,
    max_material_slots=4,
    max_texture_size=4096,
    require_power_of_two=True,
)
NAMED = replace(FACTS, name="SM_", source="oak.fbx")
SMALL = replace(FACTS, size_cm=(0.5, 0.25, 0.1))
LARGE = replace(FACTS, size_cm=(18_000.0, 1.0, 1.0))
MANY = replace(FACTS, triangles=82_000)
POLYGONS = replace(FACTS, polygons=82_000)
ONE_LOD = replace(FACTS, lods=1, nanite=False)
NO_SHAPE = replace(FACTS, simple_collisions=0, complex_as_simple=False)
COMPLEX = replace(FACTS, complex_as_simple=True)
SLOTS = replace(FACTS, material_slots=6)
WIDE = replace(FACTS, size_px=(8192, 7))
PREFIX = {"static_mesh": "SM_"}
INCOMPLETE = Finding(
    rule_id="UIV-X001",
    severity=Severity.WARNING,
    path=FACTS.path,
    measured="exceptions[2].reason, exceptions[2].approver",
    limit="UIV-P001",
)
# facts, finding made by the real check, parts required in both languages
CASES: list[tuple[AssetFacts, Finding, tuple[str, ...]]] = [
    (FACTS, only(check_name(FACTS, PREFIX).findings), ('"tree"', '"SM_"', '"SM_tree"')),
    (NAMED, only(check_name(NAMED, PREFIX).findings), ('"SM_"',)),
    (
        replace(FACTS, name="SM_a-b"),
        only(check_name(replace(FACTS, name="SM_a-b"), PREFIX).findings),
        ('"-"', "A-Z a-z 0-9 _"),
    ),
    (SMALL, only(check_size(SMALL, LIMITS).findings), ("0.5 cm", "1 cm")),
    (LARGE, only(check_size(LARGE, LIMITS).findings), ("18,000 cm", "5,000 cm")),
    (MANY, only(check_triangles(MANY, LIMITS).findings), ("82,000", "50,000")),
    (POLYGONS, only(check_triangles(POLYGONS, LIMITS).findings), ("82,000", "50,000")),
    (ONE_LOD, only(check_lods(ONE_LOD, LIMITS).findings), ("1", "3")),
    (NO_SHAPE, only(check_collision(NO_SHAPE, LIMITS).findings), ("0", "1")),
    (COMPLEX, only(check_collision(COMPLEX, LIMITS).findings), ()),
    (SLOTS, only(check_material_slots(SLOTS, LIMITS).findings), ("6", "4")),
    (WIDE, only(check_texture_size(WIDE, LIMITS).findings), ("8,192 px", "4,096 px")),
    (WIDE, only(check_power_of_two(WIDE, LIMITS).findings), ("8,192 x 7 px",)),
    (FACTS, unknown("UIV-S001"), ("UIV-S001",)),
    (FACTS, INCOMPLETE, ("UIV-P001", "exceptions[2].reason, exceptions[2].approver")),
]


@pytest.mark.parametrize(("facts", "finding", "parts"), CASES)
def test_both_languages_state_values_and_remedy(
    facts: AssetFacts, finding: Finding, parts: tuple[str, ...]
) -> None:
    english = describe(finding, facts, "en")
    japanese = describe(finding, facts, "ja")
    for message in (english, japanese):
        assert message.text and message.remedy
        assert "{" not in message.text + message.remedy
        shown = (message.text + message.remedy).replace("「", '"').replace("」", '"')
        for part in parts:
            assert part in shown
    assert english.text.isascii() and english.remedy.isascii()
    assert english.text.endswith(".") and english.remedy.endswith(".")
    assert japanese.text.endswith("。") and japanese.remedy.endswith("。")


def test_every_rule_that_can_be_reported_is_covered() -> None:
    rules = {finding.rule_id for _, finding, _ in CASES}
    names = "N001 N002 S001 P001 L001 C001 T001 T002 M001 X001 X002"
    assert rules == {f"UIV-{name}" for name in names.split()}


def test_exact_wording_and_line() -> None:
    finding = only(check_triangles(MANY, LIMITS).findings)
    assert describe(finding, MANY, "en").text == "It has 82,000 triangles (maximum 50,000)."
    assert describe(finding, MANY, "ja").text == "三角形が82,000あります（上限50,000）。"
    line = format_line(finding, MANY, "ja")
    assert line.startswith("ERROR UIV-P001 tree: 三角形が82,000あります（上限50,000）。")
    warning = format_line(replace(finding, severity=Severity.WARNING), MANY, "en")
    assert warning.startswith("WARNING UIV-P001 tree: It has 82,000 triangles (maximum 50,000). ")
    assert "\n" not in line + warning


def test_polygon_proof_is_not_reported_as_an_exact_triangle_count() -> None:
    finding = only(check_triangles(POLYGONS, LIMITS).findings)
    assert "at least 82,000 triangles" in describe(finding, POLYGONS, "en").text
    assert "82,000以上" in describe(finding, POLYGONS, "ja").text


def test_too_small_and_too_large_are_told_apart() -> None:
    small = describe(only(check_size(SMALL, LIMITS).findings), SMALL, "en").text
    large = describe(only(check_size(LARGE, LIMITS).findings), LARGE, "en").text
    assert "minimum 1 cm" in small and "maximum 5,000 cm" in large


@pytest.mark.parametrize(
    ("measured", "limit", "expected"),
    [
        (182.87998962402344, 100, "182.88 cm (maximum 100 cm)"),
        (100.004, 100.0, "100.004 cm (maximum 100 cm)"),
        (0.004, 0.001, "0.004 cm (maximum 0.001 cm)"),
        (100.00000000001, 100, "100.00000000001 cm (maximum 100 cm)"),
        (5000.000000000001, 5000, "5,000.000000000001 cm (maximum 5,000 cm)"),
        (5000.000000000001, 5000.0, "5,000.000000000001 cm (maximum 5,000 cm)"),
        (5e-300, 1e-300, "5e-300 cm (maximum 1e-300 cm)"),
        (1e300, 1234.5, "1e+300 cm (maximum 1,234.5 cm)"),
        (1.0, 0, "1 cm (maximum 0 cm)"),
    ],
)
def test_sizes_are_short_but_never_look_equal_or_zero(
    measured: float, limit: float, expected: str
) -> None:
    facts = replace(FACTS, size_cm=(measured, 0.0, 0.0))
    finding = only(check_size(facts, Limits(max_size_cm=limit)).findings)
    assert expected in describe(finding, facts, "en").text


def test_names_cannot_break_the_line_or_the_encoding() -> None:
    facts = replace(FACTS, name="a\n\ud800\u202e{x}" + "b" * 500)
    for finding in check_name(facts, PREFIX).findings:
        line = format_line(finding, facts, "en")
        line.encode("utf-8")
        assert line.isprintable() and "\\n\\ud800\\u202e{x}" in line
        assert len(line) < 400


def test_suggested_names_are_never_cut() -> None:
    facts = replace(FACTS, name="b" * 500)
    finding = only(check_name(facts, PREFIX).findings)
    assert f'"SM_{"b" * 500}"' in describe(finding, facts, "en").remedy


@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({"PIPELINE_INIT_LANG": "ja"}, "ja"),
        ({"PIPELINE_INIT_LANG": "en", "LANG": "ja_JP.UTF-8"}, "en"),
        ({"PIPELINE_INIT_LANG": "", "LANG": "ja_JP.UTF-8"}, "ja"),
        ({"LC_ALL": "C", "LC_MESSAGES": "ja", "LANG": "ja"}, "en"),
        ({"LC_MESSAGES": "Japanese_Japan.932", "LANG": "en"}, "ja"),
        ({"LANG": "ja-JP@x"}, "ja"),
        ({"LANG": "jav_ID"}, "en"),
        ({}, "en"),
    ],
)
def test_language_follows_the_same_order_as_pipeline_init(
    environ: dict[str, str], expected: str
) -> None:
    assert resolve_language(environ, "linux") == expected


def test_windows_display_language(monkeypatch: pytest.MonkeyPatch) -> None:
    module = "pipeline_ue_import_validator.messages._windows_language"
    for identifier, expected in ((0x0411, "ja"), (0x0409, "en"), (0, "en")):
        monkeypatch.setattr(module, lambda value=identifier: value)
        assert resolve_language({}, "win32") == expected
        assert resolve_language({"LANG": "C"}, "win32") == "en"
        assert resolve_language({}, "darwin") == "en"
    monkeypatch.undo()
    assert (_windows_language() > 0) is (sys.platform == "win32")
