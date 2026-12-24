from dataclasses import fields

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
    check_collision,
    check_lods,
    check_material_slots,
)


def assert_result(
    verdict: Verdict, rule: str, outcome: Outcome, measured: str | int | None, limit: str | int
) -> None:
    assert verdict.outcome is outcome
    assert verdict.undetermined == ((rule,) if outcome is Outcome.UNDETERMINED else ())
    assert verdict.findings == (
        (
            Finding(
                rule_id=rule,
                severity=Severity.ERROR,
                path="Content/A",
                measured=measured,
                limit=limit,
            ),
        )
        if outcome is Outcome.BLOCK
        else ()
    )


@pytest.mark.parametrize("stage", list(Stage))
@pytest.mark.parametrize(
    ("lods", "triangles", "polygons", "threshold", "outcome"),
    [
        (None, None, None, None, Outcome.UNDETERMINED),
        (-1, None, None, None, Outcome.UNDETERMINED),
        (0, None, None, None, Outcome.UNDETERMINED),
        (1, None, None, None, Outcome.BLOCK),
        (2, None, None, None, Outcome.PASS),
        (3, None, None, None, Outcome.PASS),
        (None, 9, None, 10, Outcome.PASS),
        (None, 10, 99, 10, Outcome.PASS),
        (0, 0, None, 0, Outcome.PASS),
        (1, 10, None, 10, Outcome.PASS),
        (1, 11, None, 10, Outcome.BLOCK),
        (None, 11, None, 10, Outcome.UNDETERMINED),
        (0, 11, None, 10, Outcome.UNDETERMINED),
        (2, None, None, 10, Outcome.PASS),
        (3, -1, -1, 10, Outcome.PASS),
        (1, None, 11, 10, Outcome.BLOCK),
        (1, -1, 11, 10, Outcome.BLOCK),
        (1, None, 10, 10, Outcome.UNDETERMINED),
        (1, None, 9, 10, Outcome.UNDETERMINED),
        (1, None, None, 10, Outcome.UNDETERMINED),
        (1, -1, -1, 10, Outcome.UNDETERMINED),
        (None, None, 11, 10, Outcome.UNDETERMINED),
        (-1, -1, 11, 10, Outcome.UNDETERMINED),
        (1, 1, 0, 0, Outcome.BLOCK),
        (1, None, 0, 0, Outcome.UNDETERMINED),
        (1, 11, 0, 10, Outcome.BLOCK),
    ],
)
def test_lods(
    stage: Stage,
    lods: int | None,
    triangles: int | None,
    polygons: int | None,
    threshold: int | None,
    outcome: Outcome,
) -> None:
    facts = AssetFacts(
        kind=AssetKind.SKELETAL_MESH,
        stage=stage,
        name="SK_A",
        path="Content/A",
        lods=lods,
        nanite=False,
        triangles=triangles,
        polygons=polygons,
    )
    limits = Limits(min_lods=2, lod_required_above_triangles=threshold)
    assert_result(check_lods(facts, limits), "UIV-L001", outcome, lods, 2)
    assert check_lods(facts, Limits(lod_required_above_triangles=threshold)) == Verdict()


@pytest.mark.parametrize("lods", [None, 0, 1])
def test_minimum_of_one_lod_always_passes(lods: int | None) -> None:
    facts = AssetFacts(
        kind=AssetKind.STATIC_MESH,
        stage=Stage.POST_CREATION,
        name="SM_A",
        path="Content/A",
        lods=lods,
    )
    assert check_lods(facts, Limits(min_lods=1)) == Verdict()


@pytest.mark.parametrize("stage", list(Stage))
@pytest.mark.parametrize("kind", list(AssetKind))
@pytest.mark.parametrize("shapes", [None, -1, 0, 1, 2])
@pytest.mark.parametrize(
    ("complex_as_simple", "allowed", "outcomes"),
    [
        (True, True, [Outcome.PASS] * 5),
        (True, False, [Outcome.BLOCK] * 5),
        (False, True, [Outcome.UNDETERMINED] * 2 + [Outcome.BLOCK] + [Outcome.PASS] * 2),
        (False, False, [Outcome.UNDETERMINED] * 2 + [Outcome.BLOCK] + [Outcome.PASS] * 2),
        (None, True, [Outcome.UNDETERMINED] * 3 + [Outcome.PASS] * 2),
        (None, False, [Outcome.UNDETERMINED] * 2 + [Outcome.BLOCK] + [Outcome.UNDETERMINED] * 2),
    ],
)
def test_collision(
    stage: Stage,
    kind: AssetKind,
    shapes: int | None,
    complex_as_simple: bool | None,
    allowed: bool,
    outcomes: list[Outcome],
) -> None:
    facts = AssetFacts(
        kind=kind,
        stage=stage,
        name="A",
        path="Content/A",
        simple_collisions=shapes,
        complex_as_simple=complex_as_simple,
    )
    outcome = outcomes[[None, -1, 0, 1, 2].index(shapes)]
    if kind is not AssetKind.STATIC_MESH:
        outcome = Outcome.PASS
    measured, limit = ("complex_as_simple", "simple") if complex_as_simple is True else (0, 1)
    assert_result(
        check_collision(facts, Limits(require_collision=True, allow_complex_as_simple=allowed)),
        "UIV-C001",
        outcome,
        measured,
        limit,
    )
    assert check_collision(facts, Limits(allow_complex_as_simple=allowed)) == Verdict()


@pytest.mark.parametrize("stage", list(Stage))
@pytest.mark.parametrize(
    ("slots", "maximum", "outcome"),
    [
        (None, 2, Outcome.UNDETERMINED),
        (-1, 2, Outcome.UNDETERMINED),
        (0, 2, Outcome.PASS),
        (1, 2, Outcome.PASS),
        (2, 2, Outcome.PASS),
        (3, 2, Outcome.BLOCK),
        (0, 0, Outcome.PASS),
        (1, 0, Outcome.BLOCK),
    ],
)
def test_material_slots(stage: Stage, slots: int | None, maximum: int, outcome: Outcome) -> None:
    facts = AssetFacts(
        kind=AssetKind.STATIC_MESH, stage=stage, name="SM_A", path="Content/A", material_slots=slots
    )
    assert_result(
        check_material_slots(facts, Limits(max_material_slots=maximum)),
        "UIV-M001",
        outcome,
        slots,
        maximum,
    )
    assert check_material_slots(facts, Limits()) == Verdict()


def test_mesh_defaults() -> None:
    facts = AssetFacts(
        kind=AssetKind.STATIC_MESH, stage=Stage.PRE_CREATION, name="SM_A", path="Content/A"
    )
    assert (
        facts.lods
        is facts.simple_collisions
        is facts.complex_as_simple
        is facts.material_slots
        is None
    )
    limits = Limits()
    assert (
        limits.min_lods is limits.lod_required_above_triangles is limits.max_material_slots is None
    )
    assert limits.require_collision is limits.allow_complex_as_simple is False
    assert all(field.kw_only for field in fields(limits))
