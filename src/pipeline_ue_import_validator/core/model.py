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
    """Describe one asset; ``path`` is project-relative with ``/`` separators.

    Measurements default to None for unknown, never zero. Bounding-box edges are
    centimeters; callers leave size_cm None when units are uncertain. Triangle
    and source polygon counts describe LOD0. LOD counts include LOD0; simple
    collisions count shapes. Complex-as-simple describes the active collision
    policy. Material slots count each repeated material separately. size_px holds
    width and height in pixels, or None when unknown.
    """

    kind: AssetKind
    stage: Stage
    name: str
    path: str
    source: str | None = None
    size_cm: tuple[float, float, float] | None = None
    triangles: int | None = None
    polygons: int | None = None
    lods: int | None = None
    nanite: bool | None = None
    simple_collisions: int | None = None
    complex_as_simple: bool | None = None
    material_slots: int | None = None
    size_px: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Limits:
    """Hold resolved limits; None means unconfigured.

    nanite_max_triangles replaces max_triangles for meshes with Nanite.
    max_texture_size limits the longest edge in pixels. The values are not validated
    here; the configuration layer does that before it creates limits.
    """

    min_size_cm: float | None = None
    max_size_cm: float | None = None
    max_triangles: int | None = None
    nanite_max_triangles: int | None = None
    min_lods: int | None = None
    lod_required_above_triangles: int | None = None
    require_collision: bool = False
    allow_complex_as_simple: bool = False
    max_material_slots: int | None = None
    max_texture_size: int | None = None
    require_power_of_two: bool = False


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
