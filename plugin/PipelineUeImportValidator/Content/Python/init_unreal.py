"""Connect the checks. The editor runs this file when it starts."""

from pipeline_ue_import_validator.unreal_adapter.startup import register

register()
del register  # the editor runs this file in the scope of its Python console
