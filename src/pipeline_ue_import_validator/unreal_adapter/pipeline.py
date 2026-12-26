"""Stop an import before any asset is created. Tried in UE 5.5.4 only."""

from typing import Any

import unreal

from ..core.model import Outcome
from ..evaluation import evaluate
from ..messages import Language, notice, printable
from .assignment import assign_names, judge_names
from .host import (
    disabled,
    load_project_configuration,
    log_problem,
    message_language,
    show_and_record,
)
from .nodes import base_name, collect, disable_all


@unreal.uclass()
class ImportValidatorPipeline(unreal.InterchangePythonPipelineBase):
    """Run last in the pipeline stack, so that no later pipeline changes what was checked."""

    @unreal.ufunction(override=True)
    def scripted_execute_pipeline(
        self, base_node_container: Any, source_datas: Any, content_base_path: str
    ) -> None:
        if not str(content_base_path):
            # The import dialog runs the pipelines for its preview before the folder is known.
            # Nothing is created then, and the import itself runs them again with the folder.
            return
        language = message_language()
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
    candidates = list(collect(container, files, base_path, configuration))
    judged = [(each, evaluate(each.facts, configuration)) for each in candidates]
    verdicts, renamed = judge_names(judged, files, configuration)
    if any(verdict.outcome is Outcome.BLOCK for verdict in verdicts):
        _stop(container, files, language)
    else:
        assign_names(renamed, language)
    facts = [each.facts for each in candidates]
    show_and_record(configuration, list(zip(facts, verdicts, strict=True)), language)


def _stop(container: Any, files: list[str], language: Language) -> None:
    """Disable the assets first, then say whether that worked."""
    try:
        stopped = disable_all(container)
    except Exception:
        stopped = False
    names = ", ".join(printable(base_name(name)) for name in files)
    unreal.log_error(notice("stopped" if stopped else "not stopped", language, detail=names))
