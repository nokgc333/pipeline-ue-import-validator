"""Validate tool settings without resolving paths, severities, or override precedence."""

import json
import math
import re
import unicodedata
import warnings
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import Any, Literal, NoReturn, TypeGuard, cast

from pipeline_init import Project
from pipeline_init.config.project import ConfigWarning
from pipeline_init.errors import PipelineInitError

from .core.model import AssetKind, Severity

DISABLE_VARIABLE = "PIPELINE_UE_IMPORT_VALIDATOR_DISABLE"
LimitValues = Mapping[AssetKind, Mapping[str, int | float | bool]]
_COUNTS = {
    "max_triangles",
    "nanite_max_triangles",
    "min_lods",
    "lod_required_above_triangles",
    "max_material_slots",
}
_SIZES = {"min_size_cm", "max_size_cm"}
_FLAGS = {"require_collision", "allow_complex_as_simple"}
_FIELDS = {
    "static_mesh": {key: key for key in _COUNTS | _SIZES | _FLAGS},
    "skeletal_mesh": {key: key for key in _COUNTS | _SIZES},
    "texture": {"max_size": "max_texture_size", "power_of_two": "require_power_of_two"},
}
_RULES = {
    f"UIV-{rule}"
    for rule in ("N001", "N002", "S001", "P001", "L001", "C001", "T001", "T002", "M001", "X001")
}
_EXCEPTABLE = _RULES - {"UIV-X001"}
_ROOT_KEYS = {
    "config_version",
    "on_unknown",
    "exclude",
    "severity",
    "naming",
    "overrides",
    "exceptions",
}
BASE = "tool.ue-import-validator"
_ABSENT = object()
_MAX_BYTES = 1024 * 1024
MAX_INTEGER = 2**63 - 1  # TOML guarantees 64-bit integers; larger ones break floats and messages


class SettingsError(PipelineInitError):
    """Report invalid settings with the source file and full dotted key."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Override:
    """Hold a validated path and immutable limits in file order, without matching."""

    path: str
    limits: LimitValues


@dataclass(frozen=True, slots=True, kw_only=True)
class PathException:
    """Allow one rule to be broken at matching paths, through the end of the expiry date."""

    path: str
    rule: str
    reason: str
    approver: str
    expires: date | None

    @property
    def missing(self) -> tuple[str, ...]:
        """Return the review keys without any letter or digit; then the exception has no effect."""
        review = {"reason": self.reason, "approver": self.approver}
        return tuple(key for key, value in review.items() if not any(map(str.isalnum, value)))

    def is_expired(self, today: date) -> bool:
        return self.expires is not None and today > self.expires


@dataclass(frozen=True, slots=True, kw_only=True)
class Settings:
    """Hold validated immutable settings; absent limits remain unconfigured.

    source is the configuration file path, so that later errors can name it.
    """

    source: str
    on_unknown: Severity = Severity.ERROR
    exclude: tuple[str, ...] = ()
    severity: Mapping[str, Severity] = field(default_factory=lambda: MappingProxyType({}))
    new_asset: Literal["assign", "check"] | None = None
    limits: LimitValues = field(default_factory=lambda: MappingProxyType({}))
    overrides: tuple[Override, ...] = ()
    exceptions: tuple[PathException, ...] = ()


def limit_key(kind: AssetKind, name: str) -> str:
    """Return the key that sets a limit in pipeline.toml."""
    return next(key for key, target in _FIELDS[kind].items() if target == name)


def is_integer(value: object) -> TypeGuard[int]:
    """Accept an integer up to MAX_INTEGER of either sign, but no boolean."""
    return type(value) is int and abs(value) <= MAX_INTEGER


def is_number(value: object) -> TypeGuard[int | float]:
    """Accept such an integer or a finite float of either sign."""
    return is_integer(value) or (isinstance(value, float) and math.isfinite(value))


def sizes_conflict(limits: Mapping[str, Any]) -> bool:
    """Return whether the minimum size is above the maximum; a missing one cannot conflict."""
    low, high = limits.get("min_size_cm"), limits.get("max_size_cm")
    return low is not None and high is not None and bool(low > high)


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key in one object")
    return result


def _tool_table(project: Project) -> object:
    """Isolate config.tools: this attribute is not in pipeline-init's frozen 1.x list."""
    return project.config.tools.get("ue-import-validator", _ABSENT)


@dataclass(frozen=True)
class Reader:
    """Validate values from one file; every failure names that file and the key."""

    source: str
    error: type[SettingsError] = SettingsError

    def fail(self, key: str, reason: str) -> NoReturn:
        raise self.error(self.source, key, reason)

    def document(self, missing: str) -> object:
        """Return the parsed JSON file; missing is the reason to give when it does not exist."""
        try:
            with open(self.source, "rb") as stream:
                data = stream.read(_MAX_BYTES + 1)
        except FileNotFoundError:
            self.fail("file", missing)
        except OSError as error:
            self.fail("file", f"cannot read: {error.strerror}")
        if len(data) > _MAX_BYTES:
            self.fail("file", "expected at most 1 MiB")
        try:
            return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)
        except (ValueError, RecursionError) as error:
            self.fail("syntax", f"expected valid UTF-8 JSON: {error}")

    def table(
        self, value: object, key: str, allowed: set[str] | None = None
    ) -> Mapping[str, object]:
        if not isinstance(value, Mapping):
            self.fail(key, "expected a table")
        table = cast(Mapping[str, object], value)
        for name in table:
            if allowed is not None and name not in allowed:
                bare = re.fullmatch(r"[A-Za-z0-9_-]+", name)
                location = f"{key}.{name if bare else json.dumps(name, ensure_ascii=False)}"
                self.fail(location, "unknown key; expected a supported key")
        return table

    def array(self, value: object, key: str) -> tuple[object, ...]:
        if not isinstance(value, tuple):
            self.fail(key, "expected an array")
        return cast(tuple[object, ...], value)

    def path(self, value: object, key: str) -> str:
        if (
            not isinstance(value, str)
            or not 0 < len(value) <= 1024
            or "\\" in value
            or re.search(r"[A-Za-z]:", value)
            or any(part in ("", ".", "..") for part in value.split("/"))
            or any(unicodedata.category(char) in ("Cc", "Cs") for char in value)
        ):
            self.fail(key, "expected a safe project-relative path of 1-1024 characters")
        return value

    def severity(self, value: object, key: str) -> Severity:
        if not isinstance(value, str) or value not in ("error", "warning"):
            self.fail(key, "expected error or warning")
        return Severity(value)

    def version(self, value: object, key: str) -> None:
        """Accept major 1; warn at the caller of the loading function for a newer minor."""
        name = key.rpartition(".")[2]
        if not isinstance(value, str) or re.fullmatch(r"[0-9]{1,9}\.[0-9]{1,9}", value) is None:
            self.fail(key, f"expected {name} as an ASCII major.minor string")
        major, minor = map(int, value.split("."))
        if major != 1:
            self.fail(key, f"expected {name} major 1")
        if minor > 0:
            warnings.warn(
                f"{self.source}: {key}: newer minor {value}; reading it as 1.0",
                ConfigWarning,
                stacklevel=3,
            )

    def exception(self, value: object, key: str) -> PathException:
        """Accept a missing reason or approver: evaluation reports it as UIV-X001."""
        table = self.table(value, key, {"path", "rule", "reason", "approver", "expires"})
        path, rule = self.path(table.get("path"), f"{key}.path"), table.get("rule")
        if not isinstance(rule, str) or rule not in _EXCEPTABLE:
            self.fail(f"{key}.rule", f"expected one of: {', '.join(sorted(_EXCEPTABLE))}")
        review = {}
        for name in ("reason", "approver"):
            text = table.get(name, "")
            if not isinstance(text, str) or len(text) > 1024:
                self.fail(f"{key}.{name}", "expected a string of at most 1024 characters")
            review[name] = text
        expires = table.get("expires")
        if expires is not None and type(expires) is not date:
            self.fail(f"{key}.expires", "expected a date without a time or quotes: 2027-03-31")
        return PathException(path=path, rule=rule, expires=expires, **review)

    def limits(self, table: Mapping[str, object], key: str) -> LimitValues:
        """Validate each table; conflicts created only by merging overrides are checked later."""
        result: dict[AssetKind, Mapping[str, int | float | bool]] = {}
        for kind, fields in _FIELDS.items():
            if kind not in table:
                continue
            location = f"{key}.{kind}"
            values = self.table(table[kind], location, set(fields))
            limits: dict[str, int | float | bool] = {}
            for name, value in values.items():
                target = fields[name]
                if name in _FLAGS or target == "require_power_of_two":
                    valid = type(value) is bool
                    expected = "expected a boolean"
                elif name in _SIZES:
                    valid = is_number(value) and value >= 0
                    expected = "expected a finite non-negative number (integers up to 2**63-1)"
                else:
                    valid = is_integer(value) and value >= 0
                    expected = "expected an integer from 0 to 2**63-1"
                if not valid:
                    self.fail(f"{location}.{name}", expected)
                limits[target] = cast(int | float | bool, value)
            if sizes_conflict(limits):
                self.fail(f"{location}.min_size_cm", "expected min_size_cm <= max_size_cm")
            result[AssetKind(kind)] = MappingProxyType(limits)
        return MappingProxyType(result)


def load_settings(project: Project) -> Settings | None:
    """Return None without a tool table; otherwise validate it or raise SettingsError."""
    raw = _tool_table(project)
    if raw is _ABSENT:
        return None
    reader = Reader(str(project.root / "pipeline.toml"))
    table = reader.table(raw, BASE)
    reader.version(table.get("config_version"), f"{BASE}.config_version")
    reader.table(table, BASE, _ROOT_KEYS | _FIELDS.keys())
    severity = reader.table(table.get("severity", {}), f"{BASE}.severity", _RULES | {"UIV-X002"})
    if "UIV-X002" in severity:
        reader.fail(f"{BASE}.severity.UIV-X002", "expected on_unknown to configure UIV-X002")
    naming = None
    if "naming" in table:
        naming_table = reader.table(table["naming"], f"{BASE}.naming", {"new_asset"})
        naming = naming_table.get("new_asset", "assign")
        if not isinstance(naming, str) or naming not in ("assign", "check"):
            reader.fail(f"{BASE}.naming.new_asset", "expected assign or check")
    overrides = []
    for index, value in enumerate(reader.array(table.get("overrides", ()), f"{BASE}.overrides")):
        location = f"{BASE}.overrides[{index}]"
        entry = reader.table(value, location, {"path", *_FIELDS})
        overrides.append(
            Override(
                path=reader.path(entry.get("path"), f"{location}.path"),
                limits=reader.limits(entry, location),
            )
        )
    exceptions = reader.array(table.get("exceptions", ()), f"{BASE}.exceptions")
    exclude = reader.array(table.get("exclude", ()), f"{BASE}.exclude")
    severities = {
        name: reader.severity(value, f"{BASE}.severity.{name}") for name, value in severity.items()
    }
    return Settings(
        source=reader.source,
        on_unknown=reader.severity(table.get("on_unknown", "error"), f"{BASE}.on_unknown"),
        exclude=tuple(
            reader.path(value, f"{BASE}.exclude[{index}]") for index, value in enumerate(exclude)
        ),
        severity=MappingProxyType(severities),
        new_asset=cast(Literal["assign", "check"] | None, naming),
        limits=reader.limits(table, BASE),
        overrides=tuple(overrides),
        exceptions=tuple(
            reader.exception(value, f"{BASE}.exceptions[{index}]")
            for index, value in enumerate(exceptions)
        ),
    )
