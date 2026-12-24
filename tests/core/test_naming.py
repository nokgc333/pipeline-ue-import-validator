import pytest

from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Severity,
    Stage,
    Verdict,
    check_name,
    plan_name,
    propose_name,
)


@pytest.mark.parametrize(
    ("prefix", "base", "expected"),
    [
        ("SM_", "Tree09_aZ", "SM_Tree09_aZ"),
        ("", "A", "A"),
        ("SM_", "", None),
        ("SM_", "Tree\n", None),
        ("S-", "Tree", None),
        ("SM_", "é", None),
        ("SM_", "\uff11", None),
        ("SM_", "A B", None),
    ],
)
def test_propose_name(prefix: str, base: str, expected: str | None) -> None:
    assert propose_name(prefix, base) == expected


@pytest.mark.parametrize(
    ("name", "base", "missing", "bad", "suggestion"),
    [
        ("SM_aZ09_", None, False, "", None),
        ("Tree", None, True, "", "SM_Tree"),
        ("sm_Tree", None, True, "", "SM_sm_Tree"),
        ("SM_", None, True, "", None),
        ("", None, True, "", None),
        ("SM_Tree\n", None, False, "\n", None),
        ("SM_é\uff11é", None, False, "é\uff11", None),
        ("A- A-", None, True, "- ", None),
        ("Tree", "Oak", True, "", "SM_Oak"),
        ("SM_", "Oak", True, "", "SM_Oak"),
        ("Tree", "", True, "", None),
        ("Tree", "Bad-Base", True, "", None),
        ("SM_", "Bad-Base", True, "", None),
        ("SM_Tree", "Other", False, "", None),
        ("Bad-", "Oak", True, "-", "SM_Oak"),
    ],
)
def test_check_name(
    name: str, base: str | None, missing: bool, bad: str, suggestion: str | None
) -> None:
    facts = AssetFacts(
        kind=AssetKind.STATIC_MESH, stage=Stage.POST_CREATION, name=name, path="Content/A"
    )
    expected: list[tuple[str, str, str, str | None]] = []
    if missing:
        expected.append(("UIV-N001", name, "SM_", suggestion))
    if bad:
        expected.append(("UIV-N002", bad, "A-Z a-z 0-9 _", None))
    findings = check_name(facts, {"static_mesh": "SM_"}, base).findings
    assert isinstance(findings, tuple)
    assert all(f.severity is Severity.ERROR and f.path == facts.path for f in findings)
    assert [(f.rule_id, f.measured, f.limit, f.suggestion) for f in findings] == expected


@pytest.mark.parametrize("kind", list(AssetKind))
@pytest.mark.parametrize("stage", list(Stage))
def test_opt_in_and_empty_prefix(kind: AssetKind, stage: Stage) -> None:
    facts = AssetFacts(kind=kind, stage=stage, name="Bad-", path="Content/A", source="source.fbx")
    assert check_name(facts, {}, "Oak") == Verdict()
    assert check_name(facts, {"other": "SM_"}) == Verdict()
    findings = check_name(facts, {kind.value: ""}).findings
    assert [finding.rule_id for finding in findings] == ["UIV-N002"]


@pytest.mark.parametrize(
    ("name", "base", "expected"),
    [
        ("SM_tree", "oak", "SM_tree"),
        ("tree_model_v003", "tree", "SM_tree"),
        ("chair", None, "SM_chair"),
        ("chair", "bad-name", "SM_chair"),
        ("bad-name", None, "SM_bad-name"),
        ("SM_", "tree", "SM_tree"),
    ],
)
def test_planned_name(name: str, base: str | None, expected: str) -> None:
    assert plan_name(name, "SM_", base) == expected
