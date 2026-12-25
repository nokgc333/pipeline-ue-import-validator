import ast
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


def changing_calls(source: str) -> list[str]:
    """Return engine functions that change, move, save or delete existing assets."""
    words = {"delete", "rename", "move", "save", "duplicate", "consolidate", "checkout"}
    return [
        node.attr
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Attribute)
        and (words & set(node.attr.split("_")) or node.attr == "set_editor_property")
    ]


def test_the_adapter_never_changes_existing_assets() -> None:
    assert changing_calls(
        "lib.delete_asset(p)\ntools.rename_assets(r)\na.set_editor_property(n, 1)"
    )
    files = list((PACKAGE / "unreal_adapter").glob("*.py"))
    assert len(files) > 5
    for file in files:
        assert changing_calls(file.read_text(encoding="utf-8")) == [], file
