"""Tell whether the checks really work in this project. Tried in UE 5.5.4 only.

The engine does not offer the Interchange project settings to Python, so the pipeline stacks are
read from the project's ``DefaultEngine.ini``. Whatever cannot be confirmed counts as a problem.
"""

import platform
from collections.abc import Iterator
from typing import Any

import unreal

from ..messages import Language, notice, printable
from ..unreal_ini import pipeline_stacks, read_settings
from .host import (
    disabled,
    engine_version,
    load_project_configuration,
    message_language,
    problem_line,
    project_folder,
)

_PLUGIN_CLASSES = {
    "Interchange": "InterchangeStaticMeshFactoryNode",
    "Data Validation": "EditorValidatorBase",
}
# The labels are the categories in the project settings.
_SETTINGS = {
    "contentimportsettings": "Import Content",
    "sceneimportsettings": "Import Into Level",
}
_SWITCH = "Interchange.FeatureFlags.Import."
_SWITCHES = ("Enable", "FBX", "GLTF", "OBJ", "PNG", "TGA")
_REGISTER = "pipeline_ue_import_validator.unreal_adapter.startup.register()"
Line = tuple[str, str]


def diagnose() -> bool:
    """Log one line for each condition and return whether all of them are met."""
    language = message_language()
    complete = not disabled(language)
    for _, line in diagnosis(language):
        good = line.startswith("OK ")
        complete = complete and good
        (unreal.log if good else unreal.log_error)(line)
    return complete


def diagnosis(language: Language) -> Iterator[Line]:
    """Yield the kind and the text of each line; the text of a met condition starts with OK."""
    for check in (_versions, _plugins, _settings, _gate, _routes, _hooks):
        try:
            for key, text in check():
                yield key, notice(key, language, detail=printable(text, None))
        except Exception as error:  # a check that fails must not hide the others
            yield "error", problem_line(error, language)


def _versions() -> Iterator[Line]:
    version = engine_version()
    supported = version is not None and version >= (5, 4)
    yield "engine" if supported else "old engine", str(unreal.SystemLibrary.get_engine_version())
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
    values = read_settings(project_folder() / "Config" / "DefaultEngine.ini")
    good: list[str] = []
    bad: list[str] = []
    unknown: list[str] = []
    for key, label in _SETTINGS.items():
        try:
            stacks = pipeline_stacks(values.get(key, ""))
        except ValueError:  # also when the engine defaults apply, which have no such pipeline
            unknown.append(label)
            continue
        for name, lists in stacks:
            safe = all(paths and is_validator(paths[-1]) for paths in lists)
            (good if safe else bad).append(f"{label} > {name}")
    if bad:
        yield "no gate", ", ".join(bad)
    if unknown:
        yield "no stacks", ", ".join(unknown)
    if not bad and not unknown:
        yield "gate", ", ".join(good)


def is_validator(path: str) -> bool:
    """Return whether the path is an asset with the pipeline of this tool."""
    asset: Any = unreal.load_asset(path)
    if not isinstance(asset, unreal.InterchangePythonPipelineAsset):
        return False
    python_class = asset.get_editor_property("python_class")
    return python_class is not None and python_class.get_name() == "ImportValidatorPipeline"


def _routes() -> Iterator[Line]:
    """Find files that the engine imports without Interchange."""
    library = unreal.SystemLibrary
    switches = [f"{_SWITCH}{name}" for name in _SWITCHES]
    # UE 5.5 has no switch for glTF and always uses Interchange; the text of a missing one is empty.
    # Other versions are not verified, so there a missing switch stays a problem.
    missing = not library.get_console_variable_string_value(f"{_SWITCH}GLTF")
    if missing and engine_version() == (5, 5):
        switches = [name for name in switches if not name.endswith("GLTF")]
    if off := [name for name in switches if not library.get_console_variable_bool_value(name)]:
        yield "bypass", ", ".join(off)


def _hooks() -> Iterator[Line]:
    imports = validation = False
    if all(hasattr(unreal, name) for name in _PLUGIN_CLASSES.values()):
        from . import startup, validator

        delegate = unreal.get_editor_subsystem(unreal.ImportSubsystem).on_asset_post_import
        imports = bool(delegate.contains_callable(validator.on_asset_post_import))
        validation = bool(startup.added_validators)
    yield ("connected", "ImportSubsystem") if imports else ("no import check", _REGISTER)
    yield ("connected", "Data Validation") if validation else ("no validation", _REGISTER)
