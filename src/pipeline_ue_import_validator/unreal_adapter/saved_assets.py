"""Check saved assets for the command ``check-assets``. Tried in UE 5.5.4 only."""

import json
import os
from pathlib import Path
from typing import Any

import unreal

from ..core.model import AssetFacts, Verdict
from ..engine_check import FOLDER_VARIABLE, REQUEST, RESULT
from ..evaluation import Configuration
from ..messages import Language, format_line, notice, printable
from .host import log_problem, message_language, problem_line, show_and_record
from .validator import judge


def _check(path: str, language: Language) -> tuple[dict[str, Any], tuple[Any, ...] | None]:
    """Return the answer for one project-relative path, and what the report needs."""
    package = "/Game/" + path.partition("/")[2].rpartition(".")[0]
    try:
        asset = unreal.load_asset(package)
        if asset is None:
            line = notice("not loaded", language, detail=printable(path, None))
            return {"path": path, "outcome": "error", "lines": [line]}, None
        judged = judge(asset)
    except Exception as error:
        log_problem(error, language)
        return {"path": path, "outcome": "error", "lines": [problem_line(error, language)]}, None
    if judged is None:
        return {"path": path, "outcome": "unchecked", "lines": []}, None
    _, facts, verdict = judged
    lines = [format_line(finding, facts, language) for finding in verdict.findings]
    return {"path": path, "outcome": str(verdict.outcome), "lines": lines}, judged


def run() -> None:
    """Answer the request in the folder that the command has prepared."""
    folder = Path(os.environ[FOLDER_VARIABLE])
    paths = json.loads((folder / REQUEST).read_text(encoding="utf-8"))
    language = message_language()
    answers = []
    configuration: Configuration | None = None
    results: list[tuple[AssetFacts, Verdict]] = []
    for path in paths:
        answer, judged = _check(path, language)
        answers.append(answer)
        if judged is not None:
            configuration, facts, verdict = judged
            results.append((facts, verdict))
    if configuration is not None:
        show_and_record(configuration, results, language)
    (folder / RESULT).write_text(json.dumps(answers), encoding="utf-8")
