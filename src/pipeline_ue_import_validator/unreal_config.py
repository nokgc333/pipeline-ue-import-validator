"""Read the naming prefixes and content root that pipeline-init shares with Unreal tools."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from pipeline_init import Project

from .core.model import AssetKind
from .settings import Reader

_FORMAT = "pipeline-init-unreal"
_FILE = f"Config/{_FORMAT}.json"
_MAX_BYTES = 1024 * 1024
_ABSENT = object()


@dataclass(frozen=True, slots=True, kw_only=True)
class UnrealConfig:
    """Hold validated immutable values; a kind without a prefix is not checked for naming."""

    content_root: str
    prefixes: Mapping[str, str]


def _content_root_override(project: Project) -> object:
    """Isolate DccConfig.settings: this attribute is not in pipeline-init's frozen 1.x list."""
    return project.dcc("unreal").settings.get("content_root", _ABSENT)


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key in one object")
    return result


def _read(reader: Reader) -> object:
    try:
        with open(reader.source, "rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
    except FileNotFoundError:
        reader.fail(
            "file",
            "not found; set enabled = true under [dcc.unreal] in pipeline.toml, "
            "then run: pipeline-init init --add-missing",
        )
    except OSError as error:
        reader.fail("file", f"cannot read: {error.strerror}")
    if len(data) > _MAX_BYTES:
        reader.fail("file", "expected at most 1 MiB")
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        reader.fail("syntax", f"expected valid UTF-8 JSON: {error}")


def load_unreal_config(project: Project) -> UnrealConfig:
    """Read the generated JSON; raise SettingsError when it is missing or invalid.

    content_root under [dcc.unreal] in pipeline.toml wins over the JSON value. Keys and asset
    kinds that this tool does not use are ignored, because pipeline-init owns the format.
    """
    reader = Reader(str(project.root / _FILE))
    table = reader.table(_read(reader), "document")
    if table.get("format") != _FORMAT:
        reader.fail("format", f"expected {_FORMAT}")
    reader.version(table.get("version"), "version")
    content_root = reader.path(table.get("content_root"), "content_root")
    override = _content_root_override(project)
    if override is not _ABSENT:
        project_reader = Reader(str(project.root / "pipeline.toml"))
        content_root = project_reader.path(override, "dcc.unreal.content_root")
    entries = reader.table(table.get("asset_prefixes"), "asset_prefixes")
    prefixes: dict[str, str] = {}
    for kind in AssetKind:
        if kind in entries:
            prefix = entries[kind]
            if not isinstance(prefix, str) or re.fullmatch(r"[A-Za-z0-9_]{1,64}", prefix) is None:
                reader.fail(f"asset_prefixes.{kind}", "expected 1-64 ASCII letters, digits or _")
            prefixes[kind] = prefix
    return UnrealConfig(content_root=content_root, prefixes=MappingProxyType(prefixes))
