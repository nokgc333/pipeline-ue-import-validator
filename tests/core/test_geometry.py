from dataclasses import FrozenInstanceError, fields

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
    check_size,
    check_triangles,
)


def assert_result(
    verdict: Verdict,
    rule: str,
    path: str,
    outcome: Outcome,
    measured: float | int | None,
    limit: float | int | None,
) -> None:
    assert verdict.outcome is outcome
    assert verdict.undetermined == ((rule,) if outcome is Outcome.UNDETERMINED else ())
    expected = (
        ()
        if outcome is not Outcome.BLOCK
        else (
            Finding(
                rule_id=rule, severity=Severity.ERROR, path=path, measured=measured, limit=limit
            ),
        )
    )
    assert verdict.findings == expected


@pytest.mark.parametrize("stage", list(Stage))
@pytest.mark.parametrize("axis", range(3))
@pytest.mark.parametrize(
    ("edge", "minimum", "maximum", "outcome", "violated"),
    [
        (9.0, 10.0, 20.0, Outcome.BLOCK, 10.0),
        (10.0, 10.0, 20.0, Outcome.PASS, None),
        (20.0, 10.0, 20.0, Outcome.PASS, None),
        (21.0, 10.0, 20.0, Outcome.BLOCK, 20.0),
        (180.0, 10.0, 5000.0, Outcome.PASS, None),
        (18000.0, 10.0, 5000.0, Outcome.BLOCK, 5000.0),
        (1.8, 10.0, 5000.0, Outcome.BLOCK, 10.0),
        (9.0, 10.0, None, Outcome.BLOCK, 10.0),
        (100.0, 10.0, None, Outcome.PASS, None),
        (21.0, None, 20.0, Outcome.BLOCK, 20.0),
        (0.0, None, 20.0, Outcome.PASS, None),
        (0.0, 0.0, 0.0, Outcome.PASS, None),
        (0.0, 10.0, None, Outcome.BLOCK, 10.0),
    ],
)
def test_size(
    stage: Stage,
    axis: int,
    edge: float,
    minimum: float | None,
    maximum: float | None,
    outcome: Outcome,
    violated: float | None,
) -> None:
    edges = [0.0, 0.0, 0.0]
    edges[axis] = edge
    facts = AssetFacts(
        kind=AssetKind.SKELETAL_MESH,
        stage=stage,
        name="SK_A",
        path="Content/A",
        size_cm=(edges[0], edges[1], edges[2]),
    )
    verdict = check_size(facts, Limits(min_size_cm=minimum, max_size_cm=maximum))
    assert_result(verdict, "UIV-S001", facts.path, outcome, edge, violated)


@pytest.mark.parametrize("stage", list(Stage))
@pytest.mark.parametrize("axis", range(3))
@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -float("inf"), -1.0, None])
def test_unknown_size(stage: Stage, axis: int, invalid: float | None) -> None:
    edges = [100.0, 100.0, 100.0]
    if invalid is not None:
        edges[axis] = invalid
    facts = AssetFacts(
        kind=AssetKind.STATIC_MESH,
        stage=stage,
        name="SM_A",
        path="Content/B",
        size_cm=None if invalid is None else (edges[0], edges[1], edges[2]),
    )
    for limits in (Limits(min_size_cm=10.0), Limits(max_size_cm=20.0)):
        assert_result(
            check_size(facts, limits), "UIV-S001", facts.path, Outcome.UNDETERMINED, None, None
        )
    assert check_size(facts, Limits()) == Verdict()


@pytest.mark.parametrize("stage", list(Stage))
@pytest.mark.parametrize(
    ("triangles", "polygons", "maximum", "outcome", "measured"),
    [
        (9, None, 10, Outcome.PASS, None),
        (10, None, 10, Outcome.PASS, None),
        (11, None, 10, Outcome.BLOCK, 11),
        (0, 100, 10, Outcome.PASS, None),
        (11, 1, 10, Outcome.BLOCK, 11),
        (0, None, 0, Outcome.PASS, None),
        (1, None, 0, Outcome.BLOCK, 1),
        (None, 11, 10, Outcome.BLOCK, 11),
        (None, 10, 10, Outcome.UNDETERMINED, None),
        (None, 9, 10, Outcome.UNDETERMINED, None),
        (None, 0, 0, Outcome.UNDETERMINED, None),
        (None, None, 10, Outcome.UNDETERMINED, None),
        (-1, 11, 10, Outcome.BLOCK, 11),
        (-1, 10, 10, Outcome.UNDETERMINED, None),
        (-1, None, 10, Outcome.UNDETERMINED, None),
        (None, -1, 10, Outcome.UNDETERMINED, None),
        (-1, -1, 10, Outcome.UNDETERMINED, None),
        (0, -1, 10, Outcome.PASS, None),
    ],
)
def test_triangles(
    stage: Stage,
    triangles: int | None,
    polygons: int | None,
    maximum: int,
    outcome: Outcome,
    measured: int | None,
) -> None:
    facts = AssetFacts(
        kind=AssetKind.STATIC_MESH,
        stage=stage,
        name="SM_A",
        path="Content/C",
        triangles=triangles,
        polygons=polygons,
    )
    verdict = check_triangles(facts, Limits(max_triangles=maximum))
    assert_result(verdict, "UIV-P001", facts.path, outcome, measured, maximum)
    assert check_triangles(facts, Limits()) == Verdict()


def test_measurement_and_limit_contracts() -> None:
    facts = AssetFacts(
        kind=AssetKind.STATIC_MESH, stage=Stage.PRE_CREATION, name="SM_A", path="Content/A"
    )
    assert facts.size_cm is None
    assert facts.triangles is facts.polygons is None
    assert check_size(facts, Limits()) == Verdict()
    limits = Limits()
    assert limits.min_size_cm is limits.max_size_cm is limits.max_triangles is None
    assert not hasattr(limits, "__dict__")
    assert all(field.kw_only for field in fields(limits))
    field = fields(limits)[0].name
    with pytest.raises(FrozenInstanceError):
        setattr(limits, field, 10)
