"""Read and disable the nodes that Interchange prepared for one source file.

Function names follow the UE 5.5 Python reference and are not verified in a real engine.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import unreal

from ..core.model import AssetFacts, AssetKind, Stage
from ..core.naming import plan_name
from ..evaluation import Configuration, source_asset
from ..image_header import read_image_size


@dataclass(frozen=True, slots=True)
class Candidate:
    """An asset that would be created; its facts already have the name that it should get."""

    node: Any
    name: str
    base: str  # the folder of the import
    folder: str  # the folder of the asset, which can be below it
    facts: AssetFacts


def _kind(node: Any) -> AssetKind | None:
    """Return the kind that has rules, or None; cube, volume and light textures have none."""
    if isinstance(node, unreal.InterchangeTextureLightProfileFactoryNode):
        return None
    for node_class, kind in (
        (unreal.InterchangeStaticMeshFactoryNode, AssetKind.STATIC_MESH),
        (unreal.InterchangeSkeletalMeshFactoryNode, AssetKind.SKELETAL_MESH),
        (unreal.InterchangeTexture2DFactoryNode, AssetKind.TEXTURE),
        (unreal.InterchangeMaterialFactoryNode, AssetKind.MATERIAL),
        (unreal.InterchangeMaterialInstanceFactoryNode, AssetKind.MATERIAL_INSTANCE),
    ):
        if isinstance(node, node_class):
            return kind
    return None


def _read(node: Any, function: str) -> Any:
    """Call a function that measures something; without it, the value is only unknown."""
    if node is None:
        return None
    method = getattr(node, function, None)
    if method is None:
        unreal.log_warning(f"{type(node).__name__}.{function} is missing in this engine version")
        return None
    return method()


def base_name(filename: str) -> str:
    """Return the last part of a Windows or POSIX path."""
    return filename.replace("\\", "/").rpartition("/")[2]


def _polygons(container: Any, factory: Any) -> int | None:
    """Add up the known polygon counts of LOD0, before the engine changes the mesh.

    Polygons have one or more triangles each, but the engine may drop zero-area ones.
    """
    lods = _read(factory, "get_lod_data_unique_ids")
    if not lods:
        return None
    counts = []
    for uid in _read(container.get_node(lods[0]), "get_mesh_uids") or ():
        node = container.get_node(uid)
        if isinstance(node, unreal.InterchangeSceneNode):  # an instance that points to a mesh
            node = container.get_node(_read(node, "get_custom_asset_instance_uid") or "")
        if isinstance(node, unreal.InterchangeMeshNode):
            counts.append(_read(node, "get_custom_polygon_count"))
    known = [count for count in counts if count is not None]
    return sum(known) if known else None


def content_folder(path: str) -> str:
    """Return a content path with single slashes and none at the end."""
    return "/" + "/".join(part for part in path.split("/") if part)


def asset_path(folder: str, name: str) -> str:
    """Convert a content folder such as ``/Game/Props`` to a project-relative asset path.

    A plugin is assumed to be directly under Plugins, because its real folder is not known here.
    """
    mount, *folders = [part for part in folder.split("/") if part]
    root = ["Content"] if mount == "Game" else ["Plugins", mount, "Content"]
    return "/".join([*root, *folders, f"{name}.uasset"])


def collect(
    container: Any, files: Sequence[str], base_path: str, configuration: Configuration
) -> Iterator[Candidate]:
    """Yield what is known before creation about each asset that would be created.

    Sizes, collisions and final LODs are left unknown; the check after creation measures them.
    """
    found = []
    for uid in container.get_nodes(unreal.InterchangeFactoryBaseNode):
        node = container.get_factory_node(uid)
        kind = _kind(node)
        if kind is not None and node.is_enabled() and not node.should_skip_node_import():
            found.append((node, kind))
    kinds = [kind for _, kind in found]
    base = content_folder(base_path)
    # With several sources, nothing tells which of them an asset comes from.
    source = base_name(files[0]) if len(files) == 1 else None
    for node, kind in found:
        original = name = str(node.get_asset_name())
        folder = content_folder(f"{base}/{node.get_custom_sub_path() or ''}")
        prefix = configuration.unreal.prefixes.get(kind)
        if configuration.settings.new_asset == "assign" and prefix is not None:
            single = kinds.count(kind) == 1
            name = plan_name(
                name, prefix, source_asset(configuration.project, source) if single else None
            )
        mesh = kind in (AssetKind.STATIC_MESH, AssetKind.SKELETAL_MESH)
        facts = AssetFacts(
            kind=kind,
            stage=Stage.PRE_CREATION,
            name=name,
            path=asset_path(folder, name),
            source=source,
            polygons=_polygons(container, node) if mesh else None,
            material_slots=(
                len(_read(node, "get_slot_material_dependencies") or ()) or None if mesh else None
            ),
            size_px=(
                read_image_size(Path(files[0]))
                if kind is AssetKind.TEXTURE and source is not None
                else None
            ),
        )
        yield Candidate(node, original, base, folder, facts)


def disable_all(container: Any) -> bool:
    """Disable every factory node, including materials and actors; return whether all are off."""
    stopped = True
    for uid in container.get_nodes(unreal.InterchangeFactoryBaseNode):
        try:
            node = container.get_factory_node(uid)
            node.set_enabled(False)
            stopped = stopped and not node.is_enabled()
        except Exception:  # keep going: every other asset must still be stopped
            stopped = False
    return stopped
