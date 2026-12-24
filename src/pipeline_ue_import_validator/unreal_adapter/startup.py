"""Connect the checks when the editor starts. Not verified in a real engine yet."""

import os

import unreal

from ..messages import resolve_language
from . import pipeline  # noqa: F401  (the engine must know the class of the pipeline)
from .host import disabled
from .validator import ImportedAssetValidator, on_asset_post_import


def register() -> None:
    """Add the checks after an import and in Data Validation; calling it again is harmless.

    The pipeline that stops imports must be added in the project settings by hand.
    """
    if disabled(resolve_language(os.environ)):
        return
    imports = unreal.get_editor_subsystem(unreal.ImportSubsystem)
    imports.on_asset_post_import.add_callable_unique(on_asset_post_import)
    validators = unreal.get_editor_subsystem(unreal.EditorValidatorSubsystem)
    validators.add_validator(ImportedAssetValidator())
