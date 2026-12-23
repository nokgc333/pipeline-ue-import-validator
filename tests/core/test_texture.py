import pytest

from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Finding,
    Limits,
    Outcome,
    Severity,
    Stage,
    Verdict,
    check_power_of_two,
    check_texture_size,
)


@pytest.mark.parametrize("stage", list(Stage))
@pytest.mark.parametrize("kind", list(AssetKind))
@pytest.mark.parametrize(
    ("size", "too_large", "not_power"),
    [
        (None, None, None),
        ((0, 8), None, None),
        ((8, 0), None, None),
        ((-1, 8), None, None),
        ((8, -1), None, None),
        ((1, 1), False, False),
        ((7, 4), False, True),
        ((4, 7), False, True),
        ((8, 4), False, False),
        ((4, 8), False, False),
        ((9, 4), True, True),
        ((4, 9), True, True),
        ((9, 9), True, True),
        ((16, 8), True, False),
    ],
)
def test_texture(
    stage: Stage,
    kind: AssetKind,
    size: tuple[int, int] | None,
    too_large: bool | None,
    not_power: bool | None,
) -> None:
    facts = AssetFacts(kind=kind, stage=stage, name="A", path="Content/A", size_px=size)
    checks = (
        (check_texture_size, "UIV-T001", too_large, Severity.ERROR, max(size) if size else None, 8),
        (
            check_power_of_two,
            "UIV-T002",
            not_power,
            Severity.WARNING,
            f"{size[0]}x{size[1]}" if size else None,
            "power of two",
        ),
    )
    for check, rule, violated, severity, measured, limit in checks:
        verdict = check(facts, Limits(max_texture_size=8, require_power_of_two=True))
        expected = Verdict(undetermined=(rule,)) if violated is None else Verdict()
        if violated:
            expected = Verdict(
                (
                    Finding(
                        rule_id=rule,
                        severity=severity,
                        path=facts.path,
                        measured=measured,
                        limit=limit,
                    ),
                )
            )
        assert verdict == expected
        assert verdict.outcome is (
            Outcome.UNDETERMINED
            if violated is None
            else Outcome.BLOCK
            if violated and severity is Severity.ERROR
            else Outcome.PASS
        )
        assert check(facts, Limits()) == Verdict()


def test_texture_defaults() -> None:
    facts = AssetFacts(kind=AssetKind.TEXTURE, stage=Stage.PRE_CREATION, name="A", path="A")
    assert facts.size_px is None
    assert Limits().max_texture_size is None
    assert Limits().require_power_of_two is False
