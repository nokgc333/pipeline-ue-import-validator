"""Check known bounding-box edges and LOD0 counts independently of import stage."""

from math import isfinite

from ._results import undetermined, violation
from .model import AssetFacts, Limits, Verdict


def check_size(facts: AssetFacts, limits: Limits) -> Verdict:
    """Compare the longest cm edge inclusively; defer unknown or invalid edges."""
    if limits.min_size_cm is None and limits.max_size_cm is None:
        return Verdict()
    if facts.size_cm is None or any(not isfinite(edge) or edge < 0 for edge in facts.size_cm):
        return undetermined("UIV-S001")
    longest = max(facts.size_cm)
    violated = None
    if limits.min_size_cm is not None and longest < limits.min_size_cm:
        violated = limits.min_size_cm
    elif limits.max_size_cm is not None and longest > limits.max_size_cm:
        violated = limits.max_size_cm
    if violated is None:
        return Verdict()
    return violation(facts, "UIV-S001", longest, violated)


def _triangles_within(facts: AssetFacts, limit: int | None) -> Verdict:
    """Use known LOD0 triangles, or prove excess from polygons; otherwise defer."""
    if limit is None:
        return Verdict()
    if facts.triangles is not None and facts.triangles >= 0:
        measured = facts.triangles
        if measured <= limit:
            return Verdict()
    elif facts.polygons is not None and facts.polygons > limit:
        measured = facts.polygons
    else:
        return undetermined("UIV-P001")
    return violation(facts, "UIV-P001", measured, limit)


def check_triangles(facts: AssetFacts, limits: Limits) -> Verdict:
    """Apply the limit for the Nanite state; when that is unknown, both limits must agree."""
    ordinary = _triangles_within(facts, limits.max_triangles)
    if limits.nanite_max_triangles is None or facts.nanite is False:
        return ordinary
    special = _triangles_within(facts, limits.nanite_max_triangles)
    if facts.nanite or special == ordinary:
        return special
    if ordinary.findings and special.findings:
        # Name the looser limit, which is certainly exceeded.
        loose = (limits.max_triangles or 0) > limits.nanite_max_triangles
        return ordinary if loose else special
    return undetermined("UIV-P001")
