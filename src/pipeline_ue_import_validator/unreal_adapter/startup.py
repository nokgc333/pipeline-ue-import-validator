"""Connect the checks when the editor starts. Tried in UE 5.5.4 only."""

import unreal

from . import pipeline  # noqa: F401  (the engine must know the class of the pipeline)
from .host import disabled, message_language
from .validator import ImportedAssetValidator, on_asset_post_import

# The engine cannot list its validators, so the self-diagnosis looks here.
added_validators: list[ImportedAssetValidator] = []


def register() -> None:
    """Add the checks after an import and in Data Validation; calling it again is harmless.

    The pipeline that stops imports is not added here: the command ``setup`` does that.
    """
    if disabled(message_language()):
        return
    imports = unreal.get_editor_subsystem(unreal.ImportSubsystem)
    imports.on_asset_post_import.add_callable_unique(on_asset_post_import)
    validators = unreal.get_editor_subsystem(unreal.EditorValidatorSubsystem)
    validator = ImportedAssetValidator()
    validators.add_validator(validator)
    added_validators[:] = [validator]
