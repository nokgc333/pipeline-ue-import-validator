"""Describe the project for the command ``setup``, and create its pipeline asset on request."""

import json
import os
from pathlib import Path
from typing import Any

import unreal

from ..engine_check import FOLDER_VARIABLE, REQUEST, RESULT
from ..project_setup import FOLDER, KEYS, NAME, PIPELINE, ProjectState, SetupError, make_plan
from ..unreal_ini import pipeline_stacks
from .diagnosis import diagnosis, is_validator
from .host import message_language, project_folder
from .pipeline import ImportValidatorPipeline

_SETTINGS = "/Script/InterchangeEngine.Default__InterchangeProjectSettings"


def _state() -> ProjectState:
    """Read the settings that the editor uses; it offers them to Python only as text."""
    source: Any = unreal.load_object(None, _SETTINGS)
    settings = {key: str(source.get_editor_property(key).export_text()) for key in KEYS}
    paths: dict[str, None] = {}
    for text in settings.values():
        try:
            stacks = pipeline_stacks(text)
        except ValueError:
            continue  # the plan refuses this text and says why
        paths |= {path: None for _, lists in stacks for each in lists for path in each}
    pipelines = tuple(path for path in paths if is_validator(path))
    return ProjectState(
        settings, pipelines, is_validator(PIPELINE), tuple(diagnosis(message_language()))
    )


def _create() -> None:
    """Create the asset that the lists name, and never touch another one."""
    if unreal.EditorAssetLibrary.does_asset_exist(PIPELINE):
        raise SetupError(f"{PIPELINE} exists, but it is not a pipeline of this tool")
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    asset: Any = tools.create_asset(NAME, FOLDER, unreal.InterchangePythonPipelineAsset, None)
    if asset is None:
        raise SetupError(f"{PIPELINE} could not be created")
    asset.set_editor_property("python_class", ImportValidatorPipeline)
    if not unreal.EditorAssetLibrary.save_loaded_asset(asset, False):
        raise SetupError(f"{PIPELINE} could not be saved")


def run() -> None:
    """Answer the request in the folder that the command has prepared."""
    folder = Path(os.environ[FOLDER_VARIABLE])
    request = json.loads((folder / REQUEST).read_text(encoding="utf-8"))
    state = _state()
    answer: dict[str, Any] = {
        "settings": state.settings,
        "pipelines": state.pipelines,
        "has_asset": state.has_asset,
        "diagnosis": state.diagnosis,
    }
    if request["create"] and not state.problems(with_gate=False):
        try:
            if make_plan(project_folder(), state, remove=False).creates_asset:
                _create()
        except SetupError as error:
            answer = {"error": str(error)}
    (folder / RESULT).write_text(json.dumps(answer), encoding="utf-8")
