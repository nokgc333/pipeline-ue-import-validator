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


def check_triangles(facts: AssetFacts, limits: Limits) -> Verdict:
    """Use known LOD0 triangles, or prove excess from polygons; otherwise defer."""
    if limits.max_triangles is None:
        return Verdict()
    if facts.triangles is not None and facts.triangles >= 0:
        measured = facts.triangles
        if measured <= limits.max_triangles:
            return Verdict()
    elif facts.polygons is not None and facts.polygons > limits.max_triangles:
        measured = facts.polygons
    else:
        return undetermined("UIV-P001")
    return violation(facts, "UIV-P001", measured, limits.max_triangles)
