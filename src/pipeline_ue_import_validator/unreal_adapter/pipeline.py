"""Stop an import before any asset is created. Not verified in a real engine yet."""

import os
from typing import Any

import unreal

from ..core.model import Outcome, Verdict
from ..evaluation import evaluate
from ..messages import Language, notice, printable, resolve_language
from .host import disabled, load_project_configuration, log_problem, show_and_record
from .nodes import base_name, collect_facts, disable_all


@unreal.uclass()
class ImportValidatorPipeline(unreal.InterchangePythonPipelineBase):
    """Run last in the pipeline stack, so that no later pipeline changes what was checked."""

    @unreal.ufunction(override=True)
    def scripted_execute_pipeline(
        self, base_node_container: Any, source_datas: Any, content_base_path: str
    ) -> None:
        language = resolve_language(os.environ)
        if disabled(language):
            return
        files: list[str] = []
        try:
            files = [str(source.get_filename()) for source in source_datas]
            _check(base_node_container, files, str(content_base_path), language)
        except Exception as error:  # never crash the editor, and never let the import pass
            _stop(base_node_container, files, language)
            log_problem(error, language)


def _check(container: Any, files: list[str], base_path: str, language: Language) -> None:
    """Judge every asset of one source file and stop all of them on any error."""
    configuration = load_project_configuration()
    if configuration is None:
        return
    results = [
        (facts, _without_names(evaluate(facts, configuration)))
        for facts in collect_facts(container, files, base_path, configuration)
    ]
    if any(verdict.outcome is Outcome.BLOCK for _, verdict in results):
        _stop(container, files, language)
    show_and_record(configuration, results, language)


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
    names = ", ".join(printable(base_name(name)) for name in files)
    unreal.log_error(notice("stopped" if stopped else "not stopped", language, detail=names))
