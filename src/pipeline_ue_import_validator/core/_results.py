"""Build single-rule verdicts without changing or interpreting measurements."""

from .model import AssetFacts, Finding, Severity, Verdict


def violation(
    facts: AssetFacts,
    rule_id: str,
    measured: str | int | float | None,
    limit: str | int | float | None,
    *,
    severity: Severity = Severity.ERROR,
) -> Verdict:
    """Return exactly one finding with the supplied severity, values and asset path."""
    return Verdict(
        (
            Finding(
                rule_id=rule_id,
                severity=severity,
                path=facts.path,
                measured=measured,
                limit=limit,
            ),
        )
    )


def undetermined(rule_id: str) -> Verdict:
    """Return no findings and exactly one undecided rule ID."""
    return Verdict(undetermined=(rule_id,))
