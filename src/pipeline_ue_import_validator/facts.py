"""Read asset facts from JSON, so that assets can be judged without Unreal Engine."""

import math
from collections.abc import Callable, Mapping
from dataclasses import fields
from os import PathLike, fspath
from typing import cast

from .core.model import AssetFacts, AssetKind, Stage
from .settings import MAX_INTEGER, Reader, SettingsError

_FORMAT = "ue-import-facts"
_KEYS = {field.name for field in fields(AssetFacts)}
_COUNTS = ("triangles", "polygons", "lods", "simple_collisions", "material_slots")
_FLAGS = ("nanite", "complex_as_simple")


class FactsError(SettingsError):
    """Report an invalid facts file: a wrong argument, not a wrong project configuration."""


def _is_text(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 1024


def _is_boolean(value: object) -> bool:
    return isinstance(value, bool)


def _is_integer(value: object) -> bool:
    return type(value) is int and abs(value) <= MAX_INTEGER


def _is_number(value: object) -> bool:
    return _is_integer(value) or (isinstance(value, float) and math.isfinite(value))


def _is_list(value: object, length: int, valid: Callable[[object], bool]) -> bool:
    return isinstance(value, list) and len(value) == length and all(map(valid, value))


def _asset(reader: Reader, value: object, key: str) -> AssetFacts:
    """Accept impossible measurements, such as -1 triangles: the checks call them undetermined."""
    table = reader.table(value, key, _KEYS)

    def optional(name: str, valid: Callable[[object], bool], expected: str) -> object:
        item = table.get(name)
        if item is not None and not valid(item):
            reader.fail(f"{key}.{name}", f"expected {expected}, or null when unknown")
        return tuple(item) if isinstance(item, list) else item

    def choice(name: str, choices: type[AssetKind] | type[Stage]) -> str:
        item = table.get(name)
        if not isinstance(item, str) or item not in list(choices):
            reader.fail(f"{key}.{name}", f"expected one of: {', '.join(choices)}")
        return item

    kind, stage = AssetKind(choice("kind", AssetKind)), Stage(choice("stage", Stage))
    if not _is_text(table.get("name")):
        reader.fail(f"{key}.name", "expected a string of 1-1024 characters")
    measured: Mapping[str, object] = {
        "source": optional("source", _is_text, "a string of 1-1024 characters"),
        "size_cm": optional(
            "size_cm", lambda item: _is_list(item, 3, _is_number), "three finite numbers"
        ),
        "size_px": optional("size_px", lambda item: _is_list(item, 2, _is_integer), "two integers"),
        **{name: optional(name, _is_boolean, "a boolean") for name in _FLAGS},
        **{name: optional(name, _is_integer, "a 64-bit integer") for name in _COUNTS},
    }
    return AssetFacts(
        kind=kind,
        stage=stage,
        name=cast(str, table["name"]),
        path=reader.path(table.get("path"), f"{key}.path"),
        **measured,  # type: ignore[arg-type]  # each value was validated above
    )


def load_facts(file: str | PathLike[str]) -> tuple[AssetFacts, ...]:
    """Return the assets in file order; raise FactsError when the file is missing or invalid."""
    reader = Reader(fspath(file), FactsError)
    table = reader.table(reader.document("not found"), "document", {"format", "version", "assets"})
    if table.get("format") != _FORMAT:
        reader.fail("format", f"expected {_FORMAT}")
    reader.version(table.get("version"), "version")
    assets = table.get("assets")
    if not isinstance(assets, list) or not assets:
        reader.fail("assets", "expected an array with at least one asset")
    return tuple(_asset(reader, value, f"assets[{index}]") for index, value in enumerate(assets))
