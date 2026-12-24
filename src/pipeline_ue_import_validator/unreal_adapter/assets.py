"""Measure assets that exist. Nothing here changes or deletes an asset.

Function names follow the UE 5.5 Python reference and are not verified in a real engine.
"""

import re
from typing import Any

import unreal

from ..core.model import AssetFacts, AssetKind, Stage
from .nodes import asset_path, base_name


def _kind(asset: Any) -> AssetKind | None:
    if isinstance(asset, unreal.TextureLightProfile):
        return None
    for asset_class, kind in (
        (unreal.StaticMesh, AssetKind.STATIC_MESH),
        (unreal.SkeletalMesh, AssetKind.SKELETAL_MESH),
        (unreal.Texture2D, AssetKind.TEXTURE),
        (unreal.Material, AssetKind.MATERIAL),
        (unreal.MaterialInstanceConstant, AssetKind.MATERIAL_INSTANCE),
    ):
        if isinstance(asset, asset_class):
            return kind
    return None


def _source(asset: Any) -> str | None:
    """Return the name of the first source file; materials, for example, have none."""
    try:
        data = asset.get_editor_property("asset_import_data")
    except Exception:  # the class has no such property
        return None
    return base_name(str(data.get_first_filename())) or None if data is not None else None


def _tag(asset: Any, name: str, pattern: str) -> tuple[int, ...] | None:
    """Read positive numbers from a value that the engine shows in the Content Browser."""
    value = unreal.AssetRegistryHelpers.create_asset_data(asset).get_tag_value(name)
    match = re.fullmatch(pattern, str(value), re.ASCII)
    numbers = tuple(map(int, match.groups())) if match else ()
    return numbers if numbers and all(numbers) else None


def _count(asset: Any, name: str) -> int | None:
    numbers = _tag(asset, name, r"(\d+)")
    return numbers[0] if numbers else None


def _measure_static_mesh(mesh: Any) -> dict[str, Any]:
    tools = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    box = mesh.get_bounding_box()
    shapes = (tools.get_simple_collision_count(mesh), tools.get_convex_collision_count(mesh))
    # With Nanite, the ordinary triangle count belongs to the reduced fallback mesh.
    nanite = tools.get_nanite_settings(mesh).enabled
    return {
        "size_cm": (box.max.x - box.min.x, box.max.y - box.min.y, box.max.z - box.min.z),
        "triangles": _count(mesh, "NaniteTriangles")
        if nanite
        else mesh.get_num_triangles(0) or None,
        "lods": mesh.get_num_lods() or None,
        "simple_collisions": sum(shapes) if min(shapes) >= 0 else None,  # negative: failed
        "complex_as_simple": tools.get_collision_complexity(mesh)
        == unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE,
        "material_slots": len(mesh.get_editor_property("static_materials")),
    }


def _measure_skeletal_mesh(mesh: Any) -> dict[str, Any]:
    half = mesh.get_imported_bounds().box_extent
    return {
        "size_cm": (half.x * 2, half.y * 2, half.z * 2),
        "triangles": _count(mesh, "Triangles"),
        "lods": unreal.SkeletalMeshEditorSubsystem.get_lod_count(mesh) or None,
        "material_slots": len(mesh.get_editor_property("materials")),
    }


def measure_asset(asset: Any) -> AssetFacts | None:
    """Return the facts of an asset, or None for a kind that has no rules."""
    kind = _kind(asset)
    if kind is None:
        return None
    measured: dict[str, Any] = {}
    if kind is AssetKind.STATIC_MESH:
        measured = _measure_static_mesh(asset)
    elif kind is AssetKind.SKELETAL_MESH:
        measured = _measure_skeletal_mesh(asset)
    elif kind is AssetKind.TEXTURE:
        measured = {"size_px": _tag(asset, "Dimensions", r"(\d+)x(\d+)")}  # of the source
    folder, _, name = asset.get_path_name().partition(".")[0].rpartition("/")
    return AssetFacts(
        kind=kind,
        stage=Stage.POST_CREATION,
        name=name,
        path=asset_path(folder, None, name),
        source=_source(asset),
        **measured,
    )
