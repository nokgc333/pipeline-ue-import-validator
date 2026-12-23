"""Engine-independent checks: plain facts in, findings out."""

from .geometry import check_size, check_triangles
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
    "check_name",
    "check_size",
    "check_triangles",
    "propose_name",
]
