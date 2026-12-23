"""Engine-independent checks: plain facts in, findings out."""

from .geometry import check_size, check_triangles
from .mesh import check_collision, check_lods, check_material_slots
from .model import AssetFacts, AssetKind, Finding, Limits, Outcome, Severity, Stage, Verdict
from .naming import check_name, propose_name

__all__ = [
    "AssetFacts",
    "AssetKind",
    "Finding",
    "Limits",
    "Outcome",
    "Severity",
    "Stage",
    "Verdict",
    "check_collision",
    "check_lods",
    "check_material_slots",
    "check_name",
    "check_size",
    "check_triangles",
    "propose_name",
]
