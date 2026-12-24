"""Check asset names against type prefixes (UIV-N001, UIV-N002)."""

from collections.abc import Mapping
from string import ascii_letters, digits

from .model import AssetFacts, Finding, Severity, Verdict

_ALLOWED = frozenset(ascii_letters + digits + "_")


def propose_name(prefix: str, base: str) -> str | None:
    """Return the prefixed name, or None when it would not be a valid asset name."""
    name = prefix + base
    return name if base and all(char in _ALLOWED for char in name) else None


def plan_name(name: str, prefix: str, base: str | None = None) -> str:
    """Return the name a new asset should get; characters that are not allowed are kept.

    base is the asset token of the source file name; pass it only when the source creates one
    asset of this kind, because two assets cannot share the name.
    """
    if name.startswith(prefix) and name != prefix:
        return name
    named = propose_name(prefix, base) if base is not None else None
    if named is not None:
        return named
    return name if name == prefix else prefix + name


def check_name(facts: AssetFacts, prefixes: Mapping[str, str], base: str | None = None) -> Verdict:
    """Return a naming verdict; ``base`` is the asset token parsed from the source file name."""
    if facts.kind not in prefixes:
        return Verdict()
    prefix = prefixes[facts.kind]
    findings = []
    missing = not facts.name.startswith(prefix)
    if missing or facts.name == prefix:
        suggestion = propose_name(prefix, base if base is not None else facts.name)
        if not missing and base is None:
            suggestion = None
        findings.append(
            Finding(
                rule_id="UIV-N001",
                severity=Severity.ERROR,
                path=facts.path,
                measured=facts.name,
                limit=prefix,
                suggestion=suggestion,
            )
        )
    offending = "".join(dict.fromkeys(char for char in facts.name if char not in _ALLOWED))
    if offending:
        findings.append(
            Finding(
                rule_id="UIV-N002",
                severity=Severity.ERROR,
                path=facts.path,
                measured=offending,
                limit="A-Z a-z 0-9 _",
            )
        )
    return Verdict(tuple(findings))
