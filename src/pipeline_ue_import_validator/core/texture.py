"""Check pixel dimensions using resolved limits, independently of kind and stage."""

from ._results import undetermined, violation
from .model import AssetFacts, Limits, Severity, Verdict


def check_texture_size(facts: AssetFacts, limits: Limits) -> Verdict:
    """Enforce an inclusive longest-edge maximum; defer unknown or invalid sizes."""
    if limits.max_texture_size is None:
        return Verdict()
    if facts.size_px is None or any(edge < 1 for edge in facts.size_px):
        return undetermined("UIV-T001")
    longest = max(facts.size_px)
    if longest > limits.max_texture_size:
        return violation(facts, "UIV-T001", longest, limits.max_texture_size)
    return Verdict()


def check_power_of_two(facts: AssetFacts, limits: Limits) -> Verdict:
    """Warn once for either non-power-of-two edge; defer unknown or invalid sizes."""
    if not limits.require_power_of_two:
        return Verdict()
    if facts.size_px is None or any(edge < 1 for edge in facts.size_px):
        return undetermined("UIV-T002")
    if any(edge & (edge - 1) for edge in facts.size_px):
        width, height = facts.size_px
        return violation(
            facts, "UIV-T002", f"{width}x{height}", "power of two", severity=Severity.WARNING
        )
    return Verdict()
