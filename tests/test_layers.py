import ast
import re
import sys
from importlib.util import resolve_name
from pathlib import Path

import pytest

ROOT = "pipeline_ue_import_validator"
CORE = f"{ROOT}.core"
ADAPTER = f"{ROOT}.unreal_adapter"
PACKAGE = Path(__file__).parents[1] / "src" / ROOT


def within(module: str, parent: str) -> bool:
    return module == parent or module.startswith(parent + ".")


def forbidden_imports(source: str, package: str) -> list[str]:
    """Return imports that a module located in ``package`` must not contain."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules = targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            modules = [base]
            targets = [base, *(f"{base}.{alias.name}" for alias in node.names)]
        else:
            continue
        if not within(package, ADAPTER):
            found += [name for name in targets if within(name, "unreal") or within(name, ADAPTER)]
        if within(package, CORE):
            found += [
                name
                for name in modules
                if name.split(".")[0] not in sys.stdlib_module_names and not within(name, CORE)
            ]
    return found


def test_package_respects_layers() -> None:
    files = list(PACKAGE.rglob("*.py"))
    assert PACKAGE / "core" / "model.py" in files
    for file in files:
        package = ".".join([ROOT, *file.relative_to(PACKAGE).parent.parts])
        assert forbidden_imports(file.read_text(encoding="utf-8"), package) == [], file


@pytest.mark.parametrize(
    ("package", "source"),
    [
        (ROOT, "import unreal"),
        (ROOT, "from unreal import Name"),
        (ROOT, "from . import unreal_adapter"),
        (ROOT, "from .unreal_adapter import hooks"),
        (ROOT, f"import {ADAPTER}.hooks"),
        (ROOT, f"from {ROOT} import unreal_adapter"),
        (ROOT, "def run():\n    from .unreal_adapter import hooks"),
        (CORE, "import pipeline_init"),
        (CORE, "from .. import cli"),
        (CORE, "from ..config import load"),
    ],
)
def test_forbidden_imports_are_found(package: str, source: str) -> None:
    assert forbidden_imports(source, package)


@pytest.mark.parametrize(
    ("package", "source"),
    [
        (ADAPTER, "import unreal\nfrom . import hooks\nfrom ..core import Verdict"),
        (ROOT, "import pipeline_init\nfrom .core import Verdict"),
        (CORE, f"import os.path\nfrom .model import Verdict\nfrom {CORE} import model"),
    ],
)
def test_allowed_imports_pass(package: str, source: str) -> None:
    assert forbidden_imports(source, package) == []


# Engine functions that the adapter may call besides those that only read (``get_...``, ``is_...``).
ENGINE_CALLS = {
    "add_callable_unique",
    "add_validator",
    "asset_fails",
    "asset_passes",
    "asset_warning",
    "contains_callable",
    "convert_relative_path_to_full",
    "create_asset_data",
    "load_asset",
    "load_module",  # an engine module, not an asset
    "log",
    "log_error",
    "log_warning",
    "project_dir",
    "set_asset_name",
    "set_enabled",
    "should_skip_node_import",
    "uclass",
    "ufunction",
}
PYTHON_CALLS = {"compile", "format_exception", "normcase", "normpath", "now", "python_version"}
PYTHON_CALLS |= {"dumps", "loads", "read_text", "write_text"}  # the request and its answer
PYTHON_CALLS |= {name for kind in (str, list, dict, re.Pattern, re.Match) for name in dir(kind)}
# Only this file creates an asset, under a name that is still free.
CREATING = "project_state.py"
CREATING_CALLS = {
    "create_asset",
    "does_asset_exist",
    "engine_config_dir",
    "export_text",
    "load_object",
    "problems",
    "save_loaded_asset",
    "set_editor_property",
}
CHANGING = re.compile(r"(set|add|remove|delete|rename|save|move|duplicate|replace|check_?out)_\w+")


def unknown_calls(source: str) -> set[str]:
    """Return called or named functions that are not known to leave existing assets alone."""
    tree = ast.parse(source)
    nodes = list(ast.walk(tree))
    own = {node.name for node in nodes if isinstance(node, ast.FunctionDef)}
    called = {
        node.func.attr
        for node in nodes
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    texts = {n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    attributes = [node for node in nodes if isinstance(node, ast.Attribute)]
    changing = {
        name for name in texts | {node.attr for node in attributes} if CHANGING.fullmatch(name)
    }
    assigned = {
        node.attr
        for node in attributes
        if isinstance(node.ctx, ast.Store)
        and not (isinstance(node.value, ast.Name) and node.value.id == "self")
    }
    reading = {name for name in called if name.startswith(("get_", "is_"))}
    return (
        (called - reading - own - ENGINE_CALLS - PYTHON_CALLS)
        | (changing - ENGINE_CALLS)
        | assigned
    )


@pytest.mark.parametrize(
    "source",
    [
        "library.delete_asset(path)",
        "meshes.remove_lods(mesh)",
        "meshes.set_nanite_settings(mesh, settings)",
        "mesh.set_editor_property(name, 1)",
        'getattr(library, "checkout_asset")(path)',
        "list(map(library.delete_asset, paths))",
        "mesh.lod_group = name",
    ],
)
def test_calls_that_change_assets_are_found(source: str) -> None:
    assert unknown_calls(source)


def test_the_adapter_never_changes_existing_assets() -> None:
    files = list((PACKAGE / "unreal_adapter").glob("*.py"))
    assert len(files) > 5
    texts = {file.name: file.read_text(encoding="utf-8") for file in files}
    assert unknown_calls("\n".join(texts.values())) == CREATING_CALLS
    del texts[CREATING]
    assert unknown_calls("\n".join(texts.values())) == set()
