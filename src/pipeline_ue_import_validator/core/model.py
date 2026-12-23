"""Data passed into and out of the checks. Nothing here knows Unreal Engine or files."""

from dataclasses import dataclass
from enum import StrEnum


class AssetKind(StrEnum):
    STATIC_MESH = "static_mesh"
    SKELETAL_MESH = "skeletal_mesh"
    TEXTURE = "texture"
    MATERIAL = "material"
    MATERIAL_INSTANCE = "material_instance"


class Stage(StrEnum):
    PRE_CREATION = "pre_creation"
    POST_CREATION = "post_creation"


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class Outcome(StrEnum):
    PASS = "pass"
    BLOCK = "block"
    UNDETERMINED = "undetermined"


@dataclass(frozen=True, slots=True, kw_only=True)
class AssetFacts:
    """Describe one asset; ``path`` is project-relative with ``/`` separators."""

    kind: AssetKind
    stage: Stage
    name: str
    path: str
    source: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Finding:
    """Record one violation and the values needed to explain it."""

    rule_id: str
    severity: Severity
    path: str
    measured: str | int | float | None
    limit: str | int | float | None
    suggestion: str | None = None


@dataclass(frozen=True, slots=True)
class Verdict:
    """Hold sorted findings and the rule IDs that could not be decided."""

    findings: tuple[Finding, ...] = ()
    undetermined: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        ordered = tuple(sorted(self.findings, key=lambda finding: (finding.rule_id, finding.path)))
        object.__setattr__(self, "findings", ordered)
        object.__setattr__(self, "undetermined", tuple(sorted(set(self.undetermined))))

    @property
    def outcome(self) -> Outcome:
        """Block on any error; otherwise never report an undecided rule as a pass."""
        if any(finding.severity == Severity.ERROR for finding in self.findings):
            return Outcome.BLOCK
        return Outcome.UNDETERMINED if self.undetermined else Outcome.PASS
