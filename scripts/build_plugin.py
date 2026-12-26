"""Build the Unreal Engine plugin as a zip that needs no other installation.

The editor adds the ``Content/Python`` folder of every enabled plugin to ``sys.path``, so the
package and its only dependency are copied next to ``init_unreal.py``.
"""

import argparse
import importlib.metadata
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "PipelineUeImportValidator"
SOURCE = ROOT / "plugin" / NAME
PACKAGE = ROOT / "src" / "pipeline_ue_import_validator"
PYTHON = "Content/Python"
SCRIPTS = ("init_unreal.py", "check_saved_assets_for_uiv.py", "set_up_project_for_uiv.py")
SUPPORTED = ((1, 0, 1), (2,))  # the same range as in pyproject.toml


def package_version() -> str:
    """Read the version without importing the package."""
    namespace = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    return namespace.split('__version__ = "')[1].split('"')[0]


def descriptor(version: str) -> bytes:
    """Return the plugin descriptor with the version of the package."""
    data = json.loads((SOURCE / f"{NAME}.uplugin").read_text(encoding="utf-8"))
    major, minor, patch = (int(part) for part in version.split("."))
    data["VersionName"] = version
    data["Version"] = major * 1_000_000 + minor * 1_000 + patch
    return (json.dumps(data, indent=2) + "\n").encode()


def dependency_files() -> dict[str, bytes]:
    """Return the installed files of pipeline-init and its license."""
    try:
        distribution = importlib.metadata.distribution("pipeline-init")
    except importlib.metadata.PackageNotFoundError:
        raise SystemExit("pipeline-init is not installed; run: uv sync") from None
    version = distribution.version
    lowest, above = SUPPORTED
    if not lowest <= tuple(int(part) for part in version.split(".") if part.isdigit()) < above:
        raise SystemExit(f"pipeline-init {version} is not supported; run: uv sync")
    found = {}
    for file in distribution.files or []:
        if file.parts[0] == "pipeline_init" and "__pycache__" not in file.parts:
            found[f"{PYTHON}/{file.as_posix()}"] = file.read_binary()
        elif file.name == "LICENSE":
            found["Licenses/pipeline-init.txt"] = file.read_binary()
    if f"{PYTHON}/pipeline_init/__init__.py" not in found or len(found) < 10:
        raise SystemExit("pipeline-init is not installed as a normal package")
    if "Licenses/pipeline-init.txt" not in found:
        raise SystemExit("the license of pipeline-init is missing")
    return found


def plugin_files() -> dict[str, bytes]:
    """Return every file of the plugin by its path inside the plugin folder."""
    files = {f"{NAME}.uplugin": descriptor(package_version())}
    files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    for script in SCRIPTS:
        files[f"{PYTHON}/{script}"] = (SOURCE / PYTHON / script).read_bytes()
    for file in PACKAGE.rglob("*"):
        if file.suffix == ".py" or file.name == "py.typed":  # no caches or stray files
            path = file.relative_to(PACKAGE.parent).as_posix()
            files[f"{PYTHON}/{path}"] = file.read_bytes()
    return files | dependency_files()


def build(output: Path) -> Path:
    """Write the zip; the same input always gives the same bytes."""
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{NAME}-{package_version()}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in sorted(plugin_files().items()):
            entry = zipfile.ZipInfo(f"{NAME}/{path}", (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, content)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist", help="Folder of the zip")
    print(build(parser.parse_args().output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
