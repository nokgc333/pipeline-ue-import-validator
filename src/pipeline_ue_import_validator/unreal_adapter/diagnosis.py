"""Tell whether the checks really work in this project. Not verified in a real engine yet.

The engine does not offer the Interchange project settings to Python, so the pipeline stacks are
read from the project's ``DefaultEngine.ini``. Whatever cannot be confirmed counts as a problem.
"""

import os
import platform
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import unreal

from ..messages import notice, printable, resolve_language
from .host import disabled, load_project_configuration, problem_line, project_folder

_PLUGIN_CLASSES = {
    "Interchange": "InterchangeStaticMeshFactoryNode",
    "Data Validation": "EditorValidatorBase",
}
_SECTION = "[/Script/InterchangeEngine.InterchangeProjectSettings]"
_SETTINGS = ("ContentImportSettings", "SceneImportSettings")
_STACK = re.compile(r'\(\s*"?([^"(),]+)"?\s*,\s*\(\s*Pipelines=(?:\(([^()]*)\))?')
_FBX_VARIABLE = "Interchange.FeatureFlags.Import.FBX"
_REGISTER = "pipeline_ue_import_validator.unreal_adapter.startup.register()"
Line = tuple[str, str]


def diagnose() -> bool:
    """Log one line for each condition and return whether all of them are met."""
    language = resolve_language(os.environ)
    complete = not disabled(language)
    for check in (_versions, _plugins, _settings, _gate, _fbx, _hooks):
        try:
            lines = [notice(key, language, detail=printable(text, None)) for key, text in check()]
        except Exception as error:  # a check that fails must not hide the others
            lines = [problem_line(error, language)]
        for line in lines:
            good = line.startswith("OK ")
            complete = complete and good
            (unreal.log if good else unreal.log_error)(line)
    return complete


def _versions() -> Iterator[Line]:
    version = str(unreal.SystemLibrary.get_engine_version())
    match = re.match(r"(\d+)\.(\d+)", version)
    supported = match is not None and (int(match[1]), int(match[2])) >= (5, 4)
    yield "engine" if supported else "old engine", version
    yield "python", platform.python_version()


def _plugins() -> Iterator[Line]:
    missing = [plugin for plugin, name in _PLUGIN_CLASSES.items() if not hasattr(unreal, name)]
    yield (
        ("missing plugins", ", ".join(missing))
        if missing
        else (
            "plugins",
            ", ".join(_PLUGIN_CLASSES),
        )
    )


def _settings() -> Iterator[Line]:
    configuration = load_project_configuration()
    if configuration is None:
        yield "no settings", "[tool.ue-import-validator]"
    else:
        yield "settings", configuration.project.config.name


def _gate() -> Iterator[Line]:
    """Look at the last pipeline of every stack, because any of them can be chosen."""
    values = _interchange_settings(project_folder() / "Config" / "DefaultEngine.ini")
    good: list[str] = []
    bad: list[str] = []
    for setting in _SETTINGS:
        stacks = _STACK.findall(values.get(setting, ""))
        if not stacks:
            bad.append(setting)  # the engine defaults apply, or the format is unknown
        for name, pipelines in stacks:
            paths = re.findall(r'[^",\s]+', pipelines)
            (good if paths and _is_validator(paths[-1]) else bad).append(name)
    yield ("no gate", ", ".join(bad)) if bad else ("gate", ", ".join(good))


def _interchange_settings(path: Path) -> dict[str, str]:
    """Return the values of one section; later ones replace earlier ones."""
    try:
        data = path.read_bytes()
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        text = data.decode("utf-16" if utf16 else "utf-8-sig")
    except (OSError, UnicodeError):
        return {}
    values: dict[str, str] = {}
    inside = False
    for line in map(str.strip, text.splitlines()):
        if line.startswith("["):
            inside = line == _SECTION
        elif inside and "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value
    return values


def _is_validator(path: str) -> bool:
    asset: Any = unreal.load_asset(path)
    if not isinstance(asset, unreal.InterchangePythonPipelineAsset):
        return False
    python_class = asset.get_editor_property("python_class")
    return python_class is not None and python_class.get_name() == "ImportValidatorPipeline"


def _fbx() -> Iterator[Line]:
    if not unreal.SystemLibrary.get_console_variable_bool_value(_FBX_VARIABLE):
        yield "legacy fbx", _FBX_VARIABLE


def _hooks() -> Iterator[Line]:
    imports = validation = False
    if all(hasattr(unreal, name) for name in _PLUGIN_CLASSES.values()):
        from . import startup, validator

        delegate = unreal.get_editor_subsystem(unreal.ImportSubsystem).on_asset_post_import
        imports = bool(delegate.contains_callable(validator.on_asset_post_import))
        validation = bool(startup.added_validators)
    yield ("connected", "ImportSubsystem") if imports else ("no import check", _REGISTER)
    yield ("connected", "Data Validation") if validation else ("no validation", _REGISTER)
