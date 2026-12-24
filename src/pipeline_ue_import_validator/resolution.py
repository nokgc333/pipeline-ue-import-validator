"""Apply validated settings to one asset: limits, exclusions, exceptions and severities."""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from pipeline_init import Project

from .core.model import AssetKind, Finding, Limits, Severity, Verdict
from .settings import BASE, Settings, SettingsError

_MAX_PATH = 4096


def _wildcard(
    pattern: Sequence[str], items: Sequence[str], star: str, same: Callable[[str, str], bool]
) -> bool:
    """Match all items; star takes zero or more. Compares at most each pair of positions once.

    Only the latest star is retried: an earlier star cannot match anything that a later one
    could not, so no recursion or exponential backtracking is needed.
    """
    position = index = resume = 0
    last_star = -1
    while index < len(items):
        if position < len(pattern) and pattern[position] == star:
            last_star, resume = position, index
            position += 1
        elif position < len(pattern) and same(pattern[position], items[index]):
            position += 1
            index += 1
        elif last_star >= 0:
            resume += 1
            position, index = last_star + 1, resume
        else:
            return False
    return all(part == star for part in pattern[position:])


def _same_segment(pattern: str, segment: str) -> bool:
    return _wildcard(pattern, segment, "*", lambda wanted, char: wanted in ("?", char))


def matches(pattern: str, path: str) -> bool:
    """Return whether a root-anchored pattern covers a whole project-relative path.

    Inside a segment, * matches zero or more characters and ? exactly one. A segment that is
    exactly ** matches zero or more segments. Everything else is literal and case-sensitive.
    Paths longer than 4096 characters never match; the ruleset matcher has its own byte limits.
    """
    if len(path) > _MAX_PATH:
        return False
    return _wildcard(pattern.split("/"), path.split("/"), "**", _same_segment)


def resolve_limits(settings: Settings, kind: AssetKind, path: str) -> Limits:
    """Merge matching overrides key by key in file order over the limits for this kind.

    Raise SettingsError when only the merged result has a minimum size above the maximum.
    The location names the override that turned a valid pair into that conflict.
    """
    values: dict[str, Any] = dict(settings.limits.get(kind, {}))
    conflict = ""
    for index, override in enumerate(settings.overrides):
        changes = override.limits.get(kind)
        if not changes or not matches(override.path, path):
            continue
        values.update(changes)
        low, high = values.get("min_size_cm"), values.get("max_size_cm")
        if low is None or high is None or low <= high:
            conflict = ""
        elif not conflict:
            key = "min_size_cm" if "min_size_cm" in changes else "max_size_cm"
            conflict = f"{BASE}.overrides[{index}].{kind}.{key}"
    if conflict:
        reason = f"expected min_size_cm <= max_size_cm after merging overrides for {path}"
        raise SettingsError(settings.source, conflict, reason)
    return Limits(**values)


def size_conflicts(settings: Settings) -> Iterator[str]:
    """Yield overrides whose size limits conflict with the base limits.

    These are only possible errors: another override that also matches can resolve them.
    """
    for index, override in enumerate(settings.overrides):
        for kind, changes in override.limits.items():
            values = {**settings.limits.get(kind, {}), **changes}
            low, high = values.get("min_size_cm"), values.get("max_size_cm")
            if low is not None and high is not None and low > high:
                yield f"{BASE}.overrides[{index}].{kind}"


def ruleset_exclusions(project: Project) -> tuple[str, ...]:
    """Isolate Ruleset.exclude: this attribute is not in pipeline-init's frozen 1.x list."""
    return project.ruleset.exclude


def is_excluded(project: Project, settings: Settings, path: str) -> bool:
    """Return whether the project ruleset or this tool's exclude list skips the asset."""
    return project.ruleset.is_excluded(path) or any(
        matches(pattern, path) for pattern in settings.exclude
    )


def apply_exceptions(verdict: Verdict, settings: Settings, path: str, today: date) -> Verdict:
    """Remove findings that an exception allows, and add UIV-X001 for each incomplete exception.

    Undecided rules stay undecided: an exception allows a known violation, not a missing check.
    """
    allowed = set()
    incomplete = []
    for index, item in enumerate(settings.exceptions):
        if not matches(item.path, path):
            continue
        if item.missing:
            incomplete.append(
                Finding(
                    rule_id="UIV-X001",
                    severity=Severity.WARNING,
                    path=path,
                    measured=", ".join(f"exceptions[{index}].{key}" for key in item.missing),
                    limit=item.rule,
                )
            )
        elif not item.is_expired(today):
            allowed.add(item.rule)
    kept = tuple(finding for finding in verdict.findings if finding.rule_id not in allowed)
    return Verdict(kept + tuple(incomplete), verdict.undetermined)


def apply_severities(verdict: Verdict, settings: Settings) -> Verdict:
    """Return a new verdict with configured severities; undecided rules stay undecided."""
    findings = tuple(
        replace(finding, severity=settings.severity.get(finding.rule_id, finding.severity))
        for finding in verdict.findings
    )
    return Verdict(findings, verdict.undetermined)
