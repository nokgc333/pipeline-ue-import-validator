"""Start Unreal Engine without a window to check saved assets, and trust only a full answer."""

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

FOLDER_VARIABLE = "PIPELINE_UE_IMPORT_VALIDATOR_FOLDER"
REQUEST = "request.json"
RESULT = "result.json"
SCRIPT = "check_saved_assets_for_uiv.py"  # the engine finds it in the plugin's Python folder
OUTCOMES = ("pass", "block", "undetermined", "unchecked", "error")
_LOG_LINES = 5


class EngineCheckError(Exception):
    """The assets could not be checked, which must never look like a pass."""


@dataclass(frozen=True, slots=True)
class SavedResult:
    """Hold what the engine found out about one saved asset."""

    path: str
    outcome: str
    lines: tuple[str, ...]


def _git(folder: Path, *arguments: str) -> bytes:
    try:
        done = subprocess.run(["git", *arguments], cwd=folder, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", b"") or str(error).encode()
        reason = detail.decode("utf-8", "replace").strip().partition("\n")[0]
        raise EngineCheckError(f"Git could not list the staged files: {reason}") from None
    return done.stdout


def _changed(project: Path, *arguments: str) -> list[str]:
    """Return the changed paths in the project folder, relative to it."""
    # Git gives some hooks GIT_DIR. Then it takes the current folder for the top of the tree.
    start = Path.cwd() if "GIT_DIR" in os.environ else project
    top = Path(os.fsdecode(_git(start, "rev-parse", "--show-toplevel").rstrip(b"\r\n"))).resolve()
    if not project.is_relative_to(top):
        raise EngineCheckError(f"{project}: not in the Git repository {top}")
    options = ("--name-only", "-z", "--no-relative", "--no-renames")
    names = _git(top, "diff", *options, *arguments).split(b"\0")
    paths = [top / os.fsdecode(name) for name in names if name]
    return [path.relative_to(project).as_posix() for path in paths if path.is_relative_to(project)]


def staged_assets(project: Path) -> list[str]:
    """Return the staged asset files and submodules that the next commit adds or changes."""
    assets = [
        name
        for name in _changed(project, "--cached", "--diff-filter=d")
        if name.lower().endswith(".uasset")
        or (name.lower().split("/")[0] == "content" and (project / name).is_dir())
    ]
    changed = set(_changed(project)) if assets else set()
    for name in assets:
        if name in changed:
            # The engine reads the saved file, so it would judge another version.
            raise EngineCheckError(f"{name}: the saved file is not the staged one; stage it again")
    return assets


def command(
    editor: Path, project_file: Path, log: Path, platform: str = sys.platform
) -> str | list[str]:
    """Return the command; on Windows as one text, because the engine splits it itself."""
    options = [
        "-run=pythonscript",
        f"-script={SCRIPT}",
        "-nullrhi",
        "-nosplash",
        "-nosound",
        "-unattended",
        "-SCCProvider=None",
    ]
    if platform == "win32":  # a Windows path cannot contain a quotation mark
        return " ".join([f'"{editor}"', f'"{project_file}"', *options, f'-abslog="{log}"'])
    return [str(editor), str(project_file), *options, f"-abslog={log}"]


def read_results(folder: Path, paths: Sequence[str]) -> list[SavedResult] | None:
    """Return one valid result for every path in order, or None."""
    try:
        data = json.loads((folder / RESULT).read_text(encoding="utf-8"))
        results = [
            SavedResult(each["path"], each["outcome"], tuple(each["lines"])) for each in data
        ]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    valid = all(
        each.outcome in OUTCOMES and all(isinstance(line, str) for line in each.lines)
        for each in results
    )
    return results if valid and [each.path for each in results] == list(paths) else None


def _log_errors(log: Path) -> str:
    """Return the last errors of the engine log; its other lines can hold private values."""
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    errors = [line.rpartition("]")[2].strip() for line in lines if ": Error: " in line]
    return "".join(f"; {line}" for line in errors[-_LOG_LINES:])


def check_in_engine(
    editor: Path,
    project_file: Path,
    paths: Sequence[str],
    *,
    timeout: float,
    environment: Mapping[str, str],
) -> list[SavedResult]:
    """Check saved assets by their project-relative paths, or raise EngineCheckError."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        (folder / REQUEST).write_text(json.dumps(list(paths)), encoding="utf-8")
        log = folder / "engine.log"
        try:
            subprocess.run(
                command(editor, project_file, log),
                cwd=project_file.parent,
                env={**environment, FOLDER_VARIABLE: name},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,  # other plugins can also cause an error code; the result decides
            )
        except OSError as error:
            raise EngineCheckError(f"Unreal Engine could not start: {error}") from None
        except subprocess.TimeoutExpired:
            raise EngineCheckError(f"Unreal Engine did not finish within {timeout:g} s") from None
        results = read_results(folder, paths)
        if results is None:
            raise EngineCheckError(
                "Unreal Engine gave no result. The project needs the enabled plugin "
                f"PipelineUeImportValidator in the same version{_log_errors(log)}"
            )
        return results
