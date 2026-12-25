from dataclasses import FrozenInstanceError, fields

import pytest

from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Finding,
    Outcome,
    Severity,
    Stage,
    Verdict,
)


def test_enum_values() -> None:
    expected = ["static_mesh", "skeletal_mesh", "texture", "material", "material_instance"]
    assert list(AssetKind) == expected
    assert list(Stage) == ["pre_creation", "post_creation"]
    assert list(Severity) == ["error", "warning"]
    assert list(Outcome) == ["pass", "block", "undetermined"]


@pytest.mark.parametrize(
    ("severities", "unknown", "expected"),
    [
        ([], (), Outcome.PASS),
        ([Severity.WARNING], (), Outcome.PASS),
        ([], ("UIV-P001",), Outcome.UNDETERMINED),
        ([Severity.WARNING], ("UIV-P001",), Outcome.UNDETERMINED),
        ([Severity.ERROR, Severity.WARNING], (), Outcome.BLOCK),
        ([Severity.WARNING, Severity.ERROR], ("UIV-P001",), Outcome.BLOCK),
    ],
)
def test_outcome(severities: list[Severity], unknown: tuple[str, ...], expected: Outcome) -> None:
    findings = tuple(
        Finding(rule_id="UIV-N001", severity=severity, path="Content/A", measured=1, limit=2.0)
        for severity in severities
    )
    assert Verdict(findings, unknown).outcome is expected


def test_ordering() -> None:
    findings = tuple(
        Finding(rule_id=rule, severity=Severity.WARNING, path=path, measured=None, limit=None)
        for rule, path in [("B", "a"), ("A", "z"), ("A", "a")]
    )
    verdict = Verdict(findings, ("B", "A", "B"))
    assert verdict.findings == (findings[2], findings[1], findings[0])
    assert verdict.undetermined == ("A", "B")
    assert Verdict(verdict.findings, verdict.undetermined) == verdict


def test_dataclass_contracts() -> None:
    facts = AssetFacts(
        kind=AssetKind.TEXTURE, stage=Stage.PRE_CREATION, name="T_A", path="Content/T_A"
    )
    finding = Finding(
        rule_id="UIV-N001", severity=Severity.ERROR, path=facts.path, measured="A", limit="T_"
    )
    assert facts.source is None and finding.suggestion is None
    assert [field.name for field in fields(facts)] == [
        "kind",
        "stage",
        "name",
        "path",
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
    ]
    for item in (facts, finding, Verdict()):
        assert not hasattr(item, "__dict__")
        field = fields(item)[0].name
        with pytest.raises(FrozenInstanceError):
            setattr(item, field, None)
    assert all(field.kw_only for item in (facts, finding) for field in fields(item))
