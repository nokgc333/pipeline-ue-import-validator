"""Imitate the parts of the ``unreal`` module that the adapter uses.

Names and return values follow the UE 5.5 Python reference and the UE 5.1 source. This is not
evidence of engine behavior: correct it when a real engine turns out to behave differently.
"""

from collections.abc import Callable
from enum import Enum
from pathlib import Path
from types import ModuleType
from typing import Any


class Vector:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.x, self.y, self.z = x, y, z


class Box:
    def __init__(self, low: Vector, high: Vector) -> None:
        self.min, self.max = low, high


class BoxSphereBounds:
    def __init__(self, extent: Vector) -> None:
        self.box_extent = extent  # half of the size


class AssetImportData:
    def __init__(self, filename: str) -> None:
        self.filename = filename

    def get_first_filename(self) -> str:
        return self.filename


class Object:
    """An asset; properties and registry tags are set by each test."""

    def __init__(self, path: str, **values: Any) -> None:
        self.path, self.values = path, values
        self.tags: dict[str, str] = values.pop("tags", {})

    def get_path_name(self) -> str:
        return f"{self.path}.{self.path.rpartition('/')[2]}"

    def get_editor_property(self, name: str) -> Any:
        if name not in self.values:
            raise Exception(f"Failed to find property '{name}'")
        return self.values[name]


class SettingsText:
    def __init__(self, text: str) -> None:
        self.text = text

    def export_text(self) -> str:
        return self.text


class StaticMesh(Object):
    def get_bounding_box(self) -> Box:
        """Return a box that includes the extensions, as UE 5.1 does."""
        size, low, high = (
            self.values["size"],
            self.extension("negative"),
            self.extension("positive"),
        )
        return Box(
            Vector(-low.x, -low.y, -low.z),
            Vector(size[0] + high.x, size[1] + high.y, size[2] + high.z),
        )

    def extension(self, side: str) -> Vector:
        extension = self.values[f"{side}_bounds_extension"]
        assert isinstance(extension, Vector)
        return extension

    def get_num_triangles(self, lod_index: int) -> int:
        return int(self.values["triangles"][lod_index])

    def get_num_lods(self) -> int:
        return len(self.values["triangles"])


class SkeletalMesh(Object):
    def get_imported_bounds(self) -> BoxSphereBounds:
        return BoxSphereBounds(Vector(*(edge / 2 for edge in self.values["size"])))


class Texture2D(Object): ...


class CurveLinearColorAtlas(Texture2D): ...


class TextureLightProfile(Texture2D): ...


class Material(Object): ...


class MaterialInstanceConstant(Object): ...


class AssetData:
    def __init__(self, asset: Object) -> None:
        self.asset = asset
        self.asset_name = asset.path.rpartition("/")[2]


class AssetRegistryHelpers:
    @staticmethod
    def create_asset_data(asset: Object) -> AssetData:
        return AssetData(asset)

    @staticmethod
    def get_tag_value(asset_data: AssetData, tag_name: str) -> str | None:
        return asset_data.asset.tags.get(tag_name)


class AssetRegistry:
    def __init__(self) -> None:
        self.assets: list[Object] = []
        self.loading = False

    def is_loading_assets(self) -> bool:
        return self.loading

    def get_assets_by_path(self, package_path: str) -> list[AssetData] | None:
        found = [each for each in self.assets if each.path.rpartition("/")[0] == package_path]
        return [AssetData(each) for each in found] or None


class CollisionTraceFlag(Enum):
    CTF_USE_DEFAULT = 0
    CTF_USE_COMPLEX_AS_SIMPLE = 3


class MeshNaniteSettings:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled


class StaticMeshEditorSubsystem:
    def get_simple_collision_count(self, static_mesh: StaticMesh) -> int:
        return int(static_mesh.values.get("simple", 0))

    def get_convex_collision_count(self, static_mesh: StaticMesh) -> int:
        return int(static_mesh.values.get("convex", 0))

    def get_collision_complexity(self, static_mesh: StaticMesh) -> CollisionTraceFlag:
        flag = static_mesh.values.get("complexity", CollisionTraceFlag.CTF_USE_DEFAULT)
        assert isinstance(flag, CollisionTraceFlag)
        return flag

    def get_nanite_settings(self, static_mesh: StaticMesh) -> MeshNaniteSettings:
        return MeshNaniteSettings(bool(static_mesh.values.get("nanite", False)))


class SkeletalMeshEditorSubsystem:
    @staticmethod
    def get_lod_count(skeletal_mesh: SkeletalMesh) -> int:
        return int(skeletal_mesh.values["lods"])


class Delegate:
    def __init__(self) -> None:
        self.callables: list[Callable[..., None]] = []

    def add_callable_unique(self, function: Callable[..., None]) -> None:
        if function not in self.callables:
            self.callables.append(function)

    def contains_callable(self, function: Callable[..., None]) -> bool:
        return function in self.callables


class ImportSubsystem:
    def __init__(self) -> None:
        self.on_asset_post_import = Delegate()


class DataValidationResult(Enum):
    INVALID = 0
    VALID = 1
    NOT_VALIDATED = 2


class EditorValidatorBase:
    def __init__(self) -> None:
        self.result = DataValidationResult.NOT_VALIDATED
        self.messages: list[tuple[str, str]] = []

    def asset_passes(self, asset: Object) -> None:
        self.result = DataValidationResult.VALID

    def asset_fails(self, asset: Object, message: str) -> None:
        self.result = DataValidationResult.INVALID
        self.messages.append(("error", message))

    def asset_warning(self, asset: Object, message: str) -> None:
        self.messages.append(("warning", message))

    def get_validation_result(self) -> DataValidationResult:
        return self.result


class EditorValidatorSubsystem:
    def __init__(self) -> None:
        self.validators: dict[str, Any] = {}

    def add_validator(self, validator: Any) -> None:
        self.validators[type(validator).__name__] = validator

    def validate(self, asset: Object) -> tuple[DataValidationResult, list[tuple[str, str]]]:
        """Run the validators as UE 5.1 does, including its check for a set state."""
        result, messages = DataValidationResult.NOT_VALIDATED, []
        for validator in self.validators.values():
            if validator.k2_can_validate_asset(asset):
                EditorValidatorBase.__init__(validator)
                result = validator.k2_validate_loaded_asset(asset)
                assert validator.result is not DataValidationResult.NOT_VALIDATED
                assert result is validator.result
                messages += validator.messages
        return result, messages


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

    def set_asset_name(self, asset_name: str) -> bool:
        if not self.stuck:
            self.label = asset_name
        return not self.stuck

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


class Class:
    def __init__(self, name: str) -> None:
        self.name = name

    def get_name(self) -> str:
        return self.name


class InterchangePythonPipelineAsset(Object):
    def __init__(self, class_name: str | None) -> None:
        python_class = Class(class_name) if class_name else None
        super().__init__("/Game/Pipelines/Pipeline", python_class=python_class)

    def set_editor_property(self, name: str, value: type) -> None:
        assert name == "python_class"
        self.values[name] = Class(value.__name__)


class SystemLibrary:
    @staticmethod
    def get_engine_version() -> str:
        return "5.5.4-40574608+++UE5+Release-5.5"


class InternationalizationLibrary:
    @staticmethod
    def get_current_language() -> str:
        return "en"


def _same(*_: Any, **__: Any) -> Callable[[Any], Any]:
    return lambda target: target


def make_module(project: Path) -> tuple[ModuleType, list[tuple[str, str]]]:
    """Return a new ``unreal`` module for one project, and the log lines written through it."""
    module = ModuleType("unreal")
    log: list[tuple[str, str]] = []
    for name, value in globals().items():
        if isinstance(value, type) and value.__module__ == __name__:
            setattr(module, name, value)
    subsystems = {
        each: each()
        for each in (StaticMeshEditorSubsystem, ImportSubsystem, EditorValidatorSubsystem)
    }
    functions = {
        # The engine returns a path that is relative to its own folder.
        "project_dir": staticmethod(lambda: "../../project/"),
        "convert_relative_path_to_full": staticmethod(
            lambda path: f"{project}/" if path == "../../project/" else path
        ),
    }
    functions["engine_config_dir"] = staticmethod(lambda: str(module.engine_config))
    paths = type("Paths", (), functions)
    entries: dict[str, object] = {"Paths": paths, "uclass": _same, "ufunction": _same}
    entries["get_editor_subsystem"] = subsystems.get
    entries["subsystems"] = subsystems
    entries["assets"] = {}
    entries["load_asset"] = lambda name: module.assets.get(name)
    entries["effective"] = {}  # the Interchange settings that the editor uses
    source = type("Settings", (), {})()
    source.get_editor_property = lambda name: SettingsText(module.effective[name])
    entries["load_object"] = lambda outer, name: source

    def create_asset(name: str, folder: str, kind: type, factory: None) -> Any:
        if module.fails == "create":
            return None
        asset = kind(None)
        module.assets[f"{folder}/{name}.{name}"] = asset
        return asset

    entries["fails"] = ""
    tools = type("AssetTools", (), {"create_asset": staticmethod(create_asset)})
    entries["AssetToolsHelpers"] = type(
        "AssetToolsHelpers", (), {"get_asset_tools": staticmethod(lambda: tools)}
    )
    library_functions = {
        "does_asset_exist": staticmethod(lambda path: path in module.assets),
        "save_loaded_asset": staticmethod(lambda asset, dirty: module.fails != "save"),
    }
    entries["EditorAssetLibrary"] = type("EditorAssetLibrary", (), library_functions)
    entries["variables"] = {}
    registry = AssetRegistry()
    helpers = type("AssetRegistryHelpers", (AssetRegistryHelpers,), {})
    helpers.get_asset_registry = staticmethod(lambda: registry)  # type: ignore[attr-defined]
    entries["AssetRegistryHelpers"] = helpers
    library = type("SystemLibrary", (SystemLibrary,), {})
    library.get_console_variable_bool_value = staticmethod(  # type: ignore[attr-defined]
        lambda name: module.variables.get(name, True) is True
    )
    library.get_console_variable_string_value = staticmethod(  # type: ignore[attr-defined]
        lambda name: {True: "true", False: "false", None: ""}[module.variables.get(name, True)]
    )
    entries["SystemLibrary"] = library
    for level in ("log", "log_warning", "log_error"):
        entries[level] = lambda text, level=level: log.append((level, text))
    for name, value in entries.items():
        setattr(module, name, value)
    return module, log
