"""Load settings from the open project, and show and record results in the editor."""

import os
import re
import traceback
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import unreal
from pipeline_init.errors import PipelineInitError

from ..core.model import AssetFacts, Severity, Verdict
from ..evaluation import Configuration, load_configuration
from ..messages import Language, format_line, notice, printable, resolve_language
from ..report import build_report, write_report
from ..settings import SettingsError

DISABLE_VARIABLE = "PIPELINE_UE_IMPORT_VALIDATOR_DISABLE"
Results = Sequence[tuple[AssetFacts, Verdict]]


def message_language() -> Language:
    """Return the language of the editor, unless ``PIPELINE_INIT_LANG`` chooses another one.

    The system settings are not enough: the launcher starts the editor without them on a Mac.
    """
    if not os.environ.get("PIPELINE_INIT_LANG"):
        try:
            editor = str(unreal.InternationalizationLibrary.get_current_language())
            return resolve_language({"PIPELINE_INIT_LANG": editor})
        except Exception:  # the language must never decide whether an asset is checked
            pass
    return resolve_language(os.environ)


def disabled(language: Language) -> bool:
    """Return whether the checks are switched off, and never let that go unnoticed."""
    if os.environ.get(DISABLE_VARIABLE) != "1":
        return False
    unreal.log_warning(notice("disabled", language, detail=DISABLE_VARIABLE))
    return True


def engine_version() -> tuple[int, int] | None:
    """Return the major and minor version, or None if the text cannot be read."""
    match = re.match(r"(\d+)\.(\d+)", str(unreal.SystemLibrary.get_engine_version()))
    return (int(match[1]), int(match[2])) if match else None


def project_folder() -> Path:
    return Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()))


def load_project_configuration() -> Configuration | None:
    """Read the settings of the open project again, or return None without a tool table."""
    root = project_folder()
    if not (root / "pipeline.toml").is_file():
        # The search would go on in the parents, whose patterns do not match the asset paths.
        raise SettingsError("pipeline.toml", str(root), "the Unreal project folder must have it")
    return load_configuration(root)


def problem_line(error: Exception, language: Language) -> str:
    """Return one line for a settings error or an unexpected error."""
    if isinstance(error, PipelineInitError):
        return printable(f"ERROR {error}", None)
    detail = printable(f"{type(error).__name__}: {error}", None)
    return notice("internal", language, detail=detail)


def log_problem(error: Exception, language: Language) -> None:
    unreal.log_error(problem_line(error, language))
    if not isinstance(error, PipelineInitError):
        unreal.log_error("".join(traceback.format_exception(error)))


def show_and_record(configuration: Configuration, results: Results, language: Language) -> None:
    """Log every finding and write one report, if there is any finding."""
    for facts, verdict in results:
        for finding in verdict.findings:
            error = finding.severity is Severity.ERROR
            log = unreal.log_error if error else unreal.log_warning
            log(format_line(finding, facts, language))
    if any(verdict.findings for _, verdict in results):
        _record(configuration, results, language)


def _record(configuration: Configuration, results: Results, language: Language) -> None:
    """Write the report; a failure must not change what happens to the import."""
    now = datetime.now(UTC)
    try:
        report = build_report(results, project=configuration.project.config.name, now=now)
        write_report(Path(configuration.project.root), report, now)
    except Exception as error:
        detail = printable(f"{type(error).__name__}: {error}", None)
        unreal.log_warning(notice("no report", language, detail=detail))
