"""Plan and write the change of the Interchange settings that the installation needs.

The engine part and the command line both use this module, so that nothing is created for a
change that cannot be written afterwards.
"""

import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .unreal_ini import change_pipelines, pipeline_stacks, read_settings, settings_in, with_settings

SETUP_SCRIPT = "set_up_project_for_uiv.py"
FOLDER = "/Game/PipelineUeImportValidator"
NAME = "ImportValidator"
PIPELINE = f"{FOLDER}/{NAME}.{NAME}"
ASSET_FILE = f"Content/PipelineUeImportValidator/{NAME}.uasset"
KEYS = {"ContentImportSettings": "Import Content", "SceneImportSettings": "Import Into Level"}
SETTINGS_FILE = "Config/DefaultEngine.ini"
_BACKUPS = "Saved/PipelineUeImportValidator"
_GATE = ("no gate", "no stacks")  # what the setup itself repairs


class SetupError(Exception):
    """The project cannot be set up; the text says what a person has to do."""


@dataclass(frozen=True, slots=True)
class ProjectState:
    """Hold what the engine says about the project."""

    settings: dict[str, str]  # the values that the editor uses now
    pipelines: tuple[str, ...]  # pipelines of this tool in the lists
    has_asset: bool
    diagnosis: tuple[tuple[str, str], ...]

    def lines(self) -> list[str]:
        """Return the lines of the self-diagnosis without those that the setup changes."""
        return [line for key, line in self.diagnosis if key not in _GATE]

    def problems(self, *, with_gate: bool) -> list[str]:
        chosen = [line for _, line in self.diagnosis] if with_gate else self.lines()
        return [line for line in chosen if not line.startswith("OK ")]


def read_state(data: Any) -> ProjectState | None:
    """Return the answer of the engine, or None if anything in it is missing or odd."""
    if isinstance(data, dict) and isinstance(data.get("error"), str):
        raise SetupError(data["error"])
    try:
        state = ProjectState(
            {key: data["settings"][key] for key in KEYS},
            tuple(data["pipelines"]),
            data["has_asset"],
            tuple((key, line) for key, line in data["diagnosis"]),
        )
    except (TypeError, KeyError, ValueError):
        return None
    texts = [
        *state.settings.values(),
        *state.pipelines,
        *(t for pair in state.diagnosis for t in pair),
    ]
    valid = all(isinstance(text, str) for text in texts) and isinstance(state.has_asset, bool)
    return state if valid and state.diagnosis else None


@dataclass(frozen=True, slots=True)
class Plan:
    """Hold the new content of the settings file."""

    original: bytes | None  # None if there is no file yet
    changed: bytes
    lists: int
    creates_asset: bool


def _inside(project: Path, name: str) -> Path:
    """Follow links, so that none is replaced by a file, but never out of the project."""
    path = (project / name).resolve()
    if not path.is_relative_to(project.resolve()):
        raise SetupError(f"{name} leads out of the project through a link")
    return path


def read_file(project: Path) -> bytes | None:
    """Return the settings file, or None if there is none; refuse one that cannot be changed."""
    path = _inside(project, SETTINGS_FILE)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise SetupError(f"{SETTINGS_FILE} cannot be read: {error}") from None
    if not os.access(path, os.W_OK):
        raise SetupError(
            f"{SETTINGS_FILE} is read-only; check it out in your version control first"
        )
    return data


def make_plan(project: Path, state: ProjectState, *, remove: bool) -> Plan:
    """Work out the new settings file without changing anything."""
    original = read_file(project)
    known = {*state.pipelines, PIPELINE}
    # A pipeline that somebody created by hand works as well; two of them would check twice.
    last = PIPELINE if PIPELINE in state.pipelines else next(iter(state.pipelines), PIPELINE)
    values, count = {}, 0
    try:
        current = settings_in(original or b"")
        for key, effective in state.settings.items():
            text = current.get(key.lower())
            if text is None:
                _refuse_personal_settings(project, key)
                text = effective
            elif pipeline_stacks(text) != pipeline_stacks(effective):
                raise SetupError(_personal(key))
            text, lists = change_pipelines(text, known, None if remove else last)
            count += lists
            if lists:
                values[key] = text
        changed = with_settings(original or b"", values)
    except ValueError as error:  # also text that cannot be decoded
        raise SetupError(
            f"the Interchange settings in {SETTINGS_FILE} cannot be changed safely ({error}); "
            "follow the steps by hand"
        ) from None
    creates = not remove and last == PIPELINE and not state.has_asset
    return Plan(original, changed, count, creates)


def _personal(key: str) -> str:
    return (
        f"the editor uses other values of {key} than {SETTINGS_FILE}. In the project settings "
        "under Engine > Interchange, click Set as Default or Reset to Defaults first"
    )


def _refuse_personal_settings(project: Path, key: str) -> None:
    """Do not turn the settings of one person into those of the whole project."""
    for path in (project / "Saved" / "Config").glob("*/Engine.ini"):
        if key.lower() in read_settings(path):
            raise SetupError(_personal(key))


def check_result(state: ProjectState, *, remove: bool) -> list[str]:
    """Return what is still wrong after the change, from the values that the editor uses."""
    known = {*state.pipelines, PIPELINE}
    problems = [] if remove else state.problems(with_gate=True)
    for key, text in state.settings.items():
        try:
            left = change_pipelines(text, known, None if remove else PIPELINE)[1]
        except ValueError as error:
            problems.append(f"ERROR {key}: {error}")
            continue
        if left:
            problems.append(f"ERROR {key}: the editor does not use the new value")
    return problems


def _replace(path: Path, data: bytes) -> None:
    """Write the whole file or nothing."""
    temporary = path.with_name(f"{path.name}.uiv-new")
    try:
        temporary.write_bytes(data)
        if path.exists():
            shutil.copymode(path, temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def apply(
    project: Path, plan: Plan, verify: Callable[[], list[str]]
) -> tuple[Path | None, list[str]]:
    """Write the plan, and take it back if ``verify`` finds a problem or fails.

    Return the backup, if there was a file, and the problems.
    """
    path, folder = _inside(project, SETTINGS_FILE), _inside(project, _BACKUPS)
    try:
        backup = None
        if plan.original is not None:
            folder.mkdir(parents=True, exist_ok=True)
            backup = folder / f"DefaultEngine-{datetime.now(UTC):%Y%m%dT%H%M%S%f}Z.ini"
            backup.write_bytes(plan.original)
        path.parent.mkdir(exist_ok=True)
        _replace(path, plan.changed)
    except OSError as error:
        raise SetupError(f"{SETTINGS_FILE} could not be written: {error}") from None
    try:
        problems = verify()
    except BaseException:
        _restore(path, plan, backup)
        raise
    if problems:
        _restore(path, plan, backup)
    return backup, problems


def _restore(path: Path, plan: Plan, backup: Path | None) -> None:
    """Put the old file back, unless something else has changed it in the meantime."""
    try:
        if path.read_bytes() != plan.changed:
            raise SetupError(f"{SETTINGS_FILE} has changed again and was not restored: {backup}")
        if plan.original is None:
            path.unlink()
        else:
            _replace(path, plan.original)
    except OSError as error:
        raise SetupError(f"{SETTINGS_FILE} could not be restored ({error}): {backup}") from None
