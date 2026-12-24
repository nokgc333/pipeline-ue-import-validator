"""Stop an import before any asset is created. Not verified in a real engine yet."""

import os
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import unreal
from pipeline_init.errors import PipelineInitError

from ..core.model import AssetFacts, Outcome, Severity, Verdict
from ..evaluation import Configuration, evaluate, load_configuration
from ..messages import Language, format_line, notice, printable, resolve_language
from ..report import build_report, write_report
from ..settings import SettingsError
from .nodes import collect_facts, disable_all

DISABLE_VARIABLE = "PIPELINE_UE_IMPORT_VALIDATOR_DISABLE"


@unreal.uclass()
class ImportValidatorPipeline(unreal.InterchangePythonPipelineBase):
    """Run last in the pipeline stack, so that no later pipeline changes what was checked."""

    @unreal.ufunction(override=True)
    def scripted_execute_pipeline(
        self, base_node_container: Any, source_datas: Any, content_base_path: str
    ) -> None:
        language = resolve_language(os.environ)
        if os.environ.get(DISABLE_VARIABLE) == "1":
            unreal.log_warning(notice("disabled", language, detail=DISABLE_VARIABLE))
            return
        files: list[str] = []
        try:
            files = [str(source.get_filename()) for source in source_datas]
            _check(base_node_container, files, str(content_base_path), language)
        except PipelineInitError as error:
            _stop(base_node_container, files, language)
            unreal.log_error(printable(f"ERROR {error}", None))
        except Exception as error:
            # Unexpected problems must stop the import, but never crash the editor.
            _stop(base_node_container, files, language)
            detail = printable(f"{type(error).__name__}: {error}", None)
            unreal.log_error(notice("internal", language, detail=detail))
            unreal.log_error(traceback.format_exc())


def _check(container: Any, files: list[str], base_path: str, language: Language) -> None:
    """Judge every asset of one source file and stop all of them on any error."""
    root = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()))
    if not (root / "pipeline.toml").is_file():
        # The search would go on in the parents, whose patterns do not match the asset paths.
        raise SettingsError("pipeline.toml", str(root), "the Unreal project folder must have it")
    configuration = load_configuration(root)
    if configuration is None:
        return
    results = [
        (facts, _without_names(evaluate(facts, configuration)))
        for facts in collect_facts(container, files, base_path, configuration)
    ]
    if any(verdict.outcome is Outcome.BLOCK for _, verdict in results):
        _stop(container, files, language)
    for facts, verdict in results:
        for finding in verdict.findings:
            error = finding.severity is Severity.ERROR
            log = unreal.log_error if error else unreal.log_warning
            log(format_line(finding, facts, language))
    if any(verdict.findings for _, verdict in results):
        _record(configuration, results, language)


def _without_names(verdict: Verdict) -> Verdict:
    """Leave names undecided: a reimport keeps the name of the existing asset, not this one."""
    names = {"UIV-N001", "UIV-N002"}
    return Verdict(
        tuple(finding for finding in verdict.findings if finding.rule_id not in names),
        (*verdict.undetermined, *(f.rule_id for f in verdict.findings if f.rule_id in names)),
    )


def _stop(container: Any, files: list[str], language: Language) -> None:
    """Disable the assets first, then say whether that worked."""
    try:
        stopped = disable_all(container)
    except Exception:
        stopped = False
    names = ", ".join(printable(name.replace("\\", "/").rpartition("/")[2]) for name in files)
    unreal.log_error(notice("stopped" if stopped else "not stopped", language, detail=names))


def _record(
    configuration: Configuration, results: list[tuple[AssetFacts, Verdict]], language: Language
) -> None:
    """Write the report; a failure must not change what happens to the import."""
    now = datetime.now(UTC)
    try:
        report = build_report(results, project=configuration.project.config.name, now=now)
        write_report(Path(configuration.project.root), report, now)
    except Exception as error:
        detail = printable(f"{type(error).__name__}: {error}", None)
        unreal.log_warning(notice("no report", language, detail=detail))
