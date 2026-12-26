"""Measure assets that exist. Nothing here changes or deletes an asset.

Function names follow the UE 5.5 Python reference and are not verified in a real engine.
"""

import re
from dataclasses import replace
from typing import Any

import unreal

from ..core.model import AssetFacts, AssetKind, Stage
from .host import engine_version
from .nodes import asset_path, base_name


def _kind(asset: Any) -> AssetKind | None:
    if isinstance(asset, (unreal.TextureLightProfile, unreal.CurveLinearColorAtlas)):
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
    helpers = unreal.AssetRegistryHelpers
    value = helpers.get_tag_value(helpers.create_asset_data(asset), name)
    match = re.fullmatch(pattern, str(value), re.ASCII)
    numbers = tuple(map(int, match.groups())) if match else ()
    return numbers if numbers and all(numbers) else None


def _count(asset: Any, name: str) -> int | None:
    numbers = _tag(asset, name, r"(\d+)")
    return numbers[0] if numbers else None


def _geometry_size(mesh: Any) -> tuple[float, float, float]:
    """Return the edges without the margins that artists add for moving vertices."""
    box = mesh.get_bounding_box()
    low = mesh.get_editor_property("negative_bounds_extension")
    high = mesh.get_editor_property("positive_bounds_extension")
    return (
        box.max.x - box.min.x - low.x - high.x,
        box.max.y - box.min.y - low.y - high.y,
        box.max.z - box.min.z - low.z - high.z,
    )


def _static_mesh_tools() -> Any:
    """Return the engine's subsystem; a commandlet has none until its module is loaded."""
    tools = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    if tools is None:
        unreal.load_module("StaticMeshEditor")
        tools = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    return tools


def _measure_static_mesh(mesh: Any) -> dict[str, Any]:
    tools = _static_mesh_tools()
    shapes = (tools.get_simple_collision_count(mesh), tools.get_convex_collision_count(mesh))
    # With Nanite, the ordinary triangle count belongs to the reduced fallback mesh.
    nanite = bool(tools.get_nanite_settings(mesh).enabled)
    return {
        "size_cm": _geometry_size(mesh),
        "triangles": _count(mesh, "NaniteTriangles")
        if nanite
        else mesh.get_num_triangles(0) or None,
        "lods": mesh.get_num_lods() or None,
        "nanite": nanite,
        "simple_collisions": sum(shapes) if min(shapes) >= 0 else None,  # negative: failed
        "complex_as_simple": tools.get_collision_complexity(mesh)
        == unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE,
        "material_slots": len(mesh.get_editor_property("static_materials")),
    }


def _skeletal_nanite(mesh: Any) -> bool | None:
    """Return whether Nanite is on, or None if that cannot be read."""
    try:
        # Not an attribute: Python shows only some properties that way (UE 5.1 PyGenUtil.cpp).
        return bool(mesh.get_editor_property("nanite_settings").enabled)
    except Exception:
        # Skeletal meshes have this setting since UE 5.5, so before it Nanite is certainly off.
        version = engine_version()
        return False if version is not None and version < (5, 5) else None


def _measure_skeletal_mesh(mesh: Any) -> dict[str, Any]:
    half = mesh.get_imported_bounds().box_extent
    nanite = _skeletal_nanite(mesh)
    return {
        "size_cm": (half.x * 2, half.y * 2, half.z * 2),
        "triangles": None
        if nanite is None
        else _count(mesh, "NaniteTriangles" if nanite else "Triangles"),
        "nanite": nanite,
        "lods": unreal.SkeletalMeshEditorSubsystem.get_lod_count(mesh) or None,
        "material_slots": len(mesh.get_editor_property("materials")),
    }


def identify(asset: Any) -> AssetFacts | None:
    """Return the facts without measurements, or None for a kind that has no rules."""
    kind = _kind(asset)
    if kind is None:
        return None
    folder, _, name = asset.get_path_name().partition(".")[0].rpartition("/")
    return AssetFacts(
        kind=kind,
        stage=Stage.POST_CREATION,
        name=name,
        path=asset_path(folder, name),
        source=_source(asset),
    )


def measure(asset: Any, facts: AssetFacts) -> AssetFacts:
    """Add the measurements of an identified asset."""
    if facts.kind is AssetKind.STATIC_MESH:
        return replace(facts, **_measure_static_mesh(asset))
    if facts.kind is AssetKind.SKELETAL_MESH:
        return replace(facts, **_measure_skeletal_mesh(asset))
    if facts.kind is AssetKind.TEXTURE:  # the size of the source, before the engine reduces it
        size = _tag(asset, "Dimensions", r"(\d+)x(\d+)")
        return replace(facts, size_px=(size[0], size[1]) if size else None)
    return facts
