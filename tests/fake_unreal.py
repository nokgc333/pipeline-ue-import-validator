"""Imitate the parts of the ``unreal`` module that the adapter uses.

Names and return values follow the UE 5.5 Python reference and the UE 5.1 source. This is not
evidence of engine behavior: correct it when a real engine turns out to behave differently.
"""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any


class InterchangeBaseNode:
    def __init__(self, uid: str, label: str = "") -> None:
        self.uid, self.label = uid, label

    def get_display_label(self) -> str:
        return self.label


class InterchangeFactoryBaseNode(InterchangeBaseNode):
    enabled = True
    skipped = False
    stuck = False
    sub_path: str | None = None

    def get_asset_name(self) -> str:
        return self.label

    def is_enabled(self) -> bool:
        return self.enabled

    def set_enabled(self, is_enabled: bool) -> bool:
        if not self.stuck:
            self.enabled = is_enabled
        return not self.stuck

    def should_skip_node_import(self) -> bool:
        return self.skipped

    def get_custom_sub_path(self) -> str | None:
        return self.sub_path


class InterchangeMeshFactoryNode(InterchangeFactoryBaseNode):
    def __init__(self, uid: str, label: str, lods: list[str], slots: dict[str, str]) -> None:
        super().__init__(uid, label)
        self.lods, self.slots = lods, slots

    def get_lod_data_unique_ids(self) -> list[str]:
        return self.lods

    def get_slot_material_dependencies(self) -> dict[str, str]:
        return self.slots


class InterchangeStaticMeshFactoryNode(InterchangeMeshFactoryNode): ...


class InterchangeSkeletalMeshFactoryNode(InterchangeMeshFactoryNode): ...


class InterchangeStaticMeshLodDataNode(InterchangeFactoryBaseNode):
    def __init__(self, uid: str, meshes: list[str]) -> None:
        super().__init__(uid)
        self.meshes = meshes

    def get_mesh_uids(self) -> list[str]:
        return self.meshes


class InterchangeTextureFactoryNode(InterchangeFactoryBaseNode): ...


class InterchangeTexture2DFactoryNode(InterchangeTextureFactoryNode): ...


class InterchangeTextureLightProfileFactoryNode(InterchangeTexture2DFactoryNode): ...


class InterchangeMaterialFactoryNode(InterchangeFactoryBaseNode): ...


class InterchangeMaterialInstanceFactoryNode(InterchangeFactoryBaseNode): ...


class InterchangeActorFactoryNode(InterchangeFactoryBaseNode): ...


class InterchangeMeshNode(InterchangeBaseNode):
    def __init__(self, uid: str, polygons: int | None) -> None:
        super().__init__(uid)
        self.polygons = polygons

    def get_custom_polygon_count(self) -> int | None:
        return self.polygons


class InterchangeSceneNode(InterchangeBaseNode):
    def __init__(self, uid: str, mesh: str | None) -> None:
        super().__init__(uid)
        self.mesh = mesh

    def get_custom_asset_instance_uid(self) -> str | None:
        return self.mesh


class InterchangeBaseNodeContainer:
    def __init__(self, *nodes: InterchangeBaseNode) -> None:
        self.nodes = {node.uid: node for node in nodes}

    def get_nodes(self, class_node: type) -> list[str]:
        return [uid for uid, node in self.nodes.items() if isinstance(node, class_node)]

    def get_node(self, node_unique_id: str) -> InterchangeBaseNode | None:
        return self.nodes.get(node_unique_id)

    def get_factory_node(self, node_unique_id: str) -> InterchangeFactoryBaseNode | None:
        node = self.nodes.get(node_unique_id)
        return node if isinstance(node, InterchangeFactoryBaseNode) else None


class InterchangeSourceData:
    def __init__(self, filename: str) -> None:
        self.filename = filename

    def get_filename(self) -> str:
        return self.filename


class InterchangePythonPipelineBase: ...


def _same(*_: Any, **__: Any) -> Callable[[Any], Any]:
    return lambda target: target


def make_module(project: Path) -> tuple[ModuleType, list[tuple[str, str]]]:
    """Return a new ``unreal`` module for one project, and the log lines written through it."""
    module = ModuleType("unreal")
    log: list[tuple[str, str]] = []
    for name, value in globals().items():
        if name.startswith("Interchange"):
            setattr(module, name, value)
    functions = {
        # The engine returns a path that is relative to its own folder.
        "project_dir": staticmethod(lambda: "../../project/"),
        "convert_relative_path_to_full": staticmethod(
            lambda path: f"{project}/" if path == "../../project/" else path
        ),
    }
    paths = type("Paths", (), functions)
    entries: dict[str, object] = {"Paths": paths, "uclass": _same, "ufunction": _same}
    for level in ("log", "log_warning", "log_error"):
        entries[level] = lambda text, level=level: log.append((level, text))
    for name, value in entries.items():
        setattr(module, name, value)
    return module, log
