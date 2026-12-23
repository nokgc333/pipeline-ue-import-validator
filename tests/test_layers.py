import ast
import sys
from pathlib import Path

PACKAGE = Path(__file__).parents[1] / "src" / "pipeline_ue_import_validator"
CORE = "pipeline_ue_import_validator.core"


def test_import_layers() -> None:
    files = list(PACKAGE.rglob("*.py"))
    core_files = [file for file in files if file.is_relative_to(PACKAGE / "core")]
    assert files and core_files
    for file in files:
        relative = file.relative_to(PACKAGE)
        in_core = file in core_files
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            names = [alias.name for alias in node.names]
            modules = names if isinstance(node, ast.Import) else [node.module or ""]
            if relative.parts[0] != "unreal_adapter":
                assert all(module.split(".")[0] != "unreal" for module in modules), file
                if isinstance(node, ast.ImportFrom) and not node.module:
                    assert "unreal" not in names, file
            if not in_core:
                continue
            if isinstance(node, ast.ImportFrom) and node.level:
                assert node.level < len(relative.parts), file
            else:
                assert all(
                    module.split(".")[0] in sys.stdlib_module_names
                    or module == CORE
                    or module.startswith(CORE + ".")
                    for module in modules
                ), file
