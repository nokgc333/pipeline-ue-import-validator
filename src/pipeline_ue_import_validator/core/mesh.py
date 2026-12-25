"""Check mesh measurements and collision policy independently of import stage."""

from ._results import undetermined, violation
from .model import AssetFacts, AssetKind, Limits, Verdict


def check_lods(facts: AssetFacts, limits: Limits) -> Verdict:
    """Require enough LODs above an optional triangle threshold; defer unknowns.

    Every mesh has LOD0, so a minimum of one is always met. Nanite replaces LODs.
    """
    if limits.min_lods is None or limits.min_lods <= 1 or facts.nanite:
        return Verdict()
    lods = facts.lods
    if lods is not None and lods >= limits.min_lods:
        return Verdict()
    applies: bool | None = True
    threshold = limits.lod_required_above_triangles
    if threshold is not None:
        if facts.triangles is not None and facts.triangles >= 0:
            applies = facts.triangles > threshold
        elif facts.polygons is not None and facts.polygons > threshold:
            applies = True
        else:
            applies = None
    if applies is False:
        return Verdict()
    if lods is None or lods < 1 or applies is None or facts.nanite is None:
        return undetermined("UIV-L001")
    return violation(facts, "UIV-L001", lods, limits.min_lods)


def check_collision(facts: AssetFacts, limits: Limits) -> Verdict:
    """Require static-mesh collision under the active policy; defer unknowns."""
    if not limits.require_collision or facts.kind is not AssetKind.STATIC_MESH:
        return Verdict()
    if facts.complex_as_simple is True:
        if limits.allow_complex_as_simple:
            return Verdict()
        return violation(facts, "UIV-C001", "complex_as_simple", "simple")
    shapes = facts.simple_collisions
    if shapes is None or shapes < 0:
        return undetermined("UIV-C001")
    if shapes > 0:
        if facts.complex_as_simple is False or limits.allow_complex_as_simple:
            return Verdict()
    elif facts.complex_as_simple is False or not limits.allow_complex_as_simple:
        return violation(facts, "UIV-C001", 0, 1)
    return undetermined("UIV-C001")


def check_material_slots(facts: AssetFacts, limits: Limits) -> Verdict:
    """Enforce an inclusive slot maximum; defer missing or negative counts."""
    if limits.max_material_slots is None:
        return Verdict()
    slots = facts.material_slots
    if slots is None or slots < 0:
        return undetermined("UIV-M001")
    if slots > limits.max_material_slots:
        return violation(facts, "UIV-M001", slots, limits.max_material_slots)
    return Verdict()
