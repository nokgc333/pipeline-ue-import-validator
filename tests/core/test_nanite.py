"""Check the rules for Nanite meshes, and for meshes whose Nanite state is unknown."""

import pytest

from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Limits,
    Outcome,
    Stage,
    check_lods,
    check_triangles,
)

PASS, BLOCK, UNKNOWN = Outcome.PASS, Outcome.BLOCK, Outcome.UNDETERMINED


def mesh(nanite: bool | None, **measured: int | None) -> AssetFacts:
    return AssetFacts(
        kind=AssetKind.STATIC_MESH,
        stage=Stage.POST_CREATION,
        name="SM_A",
        path="Content/A",
        nanite=nanite,
        **measured,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("nanite", "lods", "triangles", "outcome"),
    [
        (True, 1, 99, PASS),
        (True, None, None, PASS),
        (False, 1, 99, BLOCK),
        (None, 1, 99, UNKNOWN),
        (None, None, 99, UNKNOWN),
        (None, 3, 99, PASS),  # enough either way
        (None, 1, 10, PASS),  # too small to need LODs either way
    ],
)
def test_nanite_meshes_need_no_lods(
    nanite: bool | None, lods: int | None, triangles: int | None, outcome: Outcome
) -> None:
    for extra in (None, 5):  # with and without a separate triangle limit
        chosen = Limits(min_lods=3, lod_required_above_triangles=10, nanite_max_triangles=extra)
        assert check_lods(mesh(nanite, lods=lods, triangles=triangles), chosen).outcome is outcome


@pytest.mark.parametrize(
    ("nanite", "ordinary", "special", "triangles", "limit"),
    [
        (True, 10, 100, 100, None),
        (True, 10, 100, 101, 100),
        (True, 10, None, 11, 10),
        (True, None, 100, 101, 100),
        (True, 100, 10, 50, 10),  # the separate limit can also be the stricter one
        (False, 10, 100, 11, 10),
        (False, None, 100, 101, None),
        (None, 10, 100, 10, None),
        (None, 10, 100, 101, 100),  # too many either way
        (None, 10, None, 11, 10),
        (None, 10, 10, 11, 10),
    ],
)
def test_nanite_meshes_can_have_their_own_triangle_limit(
    nanite: bool | None,
    ordinary: int | None,
    special: int | None,
    triangles: int,
    limit: int | None,
) -> None:
    limits = Limits(max_triangles=ordinary, nanite_max_triangles=special)
    verdict = check_triangles(mesh(nanite, triangles=triangles), limits)
    assert verdict.undetermined == ()
    assert [finding.limit for finding in verdict.findings] == ([] if limit is None else [limit])


@pytest.mark.parametrize(
    ("ordinary", "special", "triangles"), [(10, 100, 50), (100, 10, 50), (None, 100, 101)]
)
def test_an_unknown_nanite_state_is_undetermined_when_it_matters(
    ordinary: int | None, special: int, triangles: int
) -> None:
    limits = Limits(max_triangles=ordinary, nanite_max_triangles=special)
    for measured in ({"triangles": triangles}, {"polygons": triangles}, {}):
        verdict = check_triangles(mesh(None, **measured), limits)
        assert (verdict.outcome, verdict.undetermined) == (UNKNOWN, ("UIV-P001",))
