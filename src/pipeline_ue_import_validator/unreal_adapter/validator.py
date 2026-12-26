"""Check assets after an import and in Data Validation. Tried in UE 5.5.4 only."""

from typing import Any

import unreal

from ..core.model import AssetFacts, Outcome, Severity, Verdict
from ..evaluation import Configuration, evaluate, is_checked
from ..messages import format_line, notice, printable
from ..resolution import is_excluded
from .assets import identify, measure
from .host import (
    load_project_configuration,
    log_problem,
    message_language,
    problem_line,
    show_and_record,
)


def _identify(asset: Any) -> tuple[Configuration, AssetFacts] | None:
    """Return None when no rule applies to the asset; nothing is measured yet."""
    facts = identify(asset)
    configuration = load_project_configuration() if facts is not None else None
    if facts is None or configuration is None:
        return None
    if is_excluded(configuration.project, configuration.settings, facts.path):
        return None
    return (configuration, facts) if is_checked(facts, configuration) else None


def _judge(asset: Any) -> tuple[Configuration, AssetFacts, Verdict] | None:
    """Measure and judge an asset now, or return None when no rule applies to it."""
    identified = _identify(asset)
    if identified is None:
        return None
    configuration, facts = identified
    facts = measure(asset, facts)
    return configuration, facts, evaluate(facts, configuration)


def on_asset_post_import(_factory: Any, asset: Any) -> None:
    """Report an imported or reimported asset, which always stays as it is.

    The engine passes no asset after a failed import, for example after this tool stopped it.
    """
    if asset is None:
        return
    language = message_language()
    try:
        judged = _judge(asset)
        if judged is None:
            return
        configuration, facts, verdict = judged
        if verdict.outcome is Outcome.BLOCK:
            unreal.log_error(notice("imported", language, detail=printable(facts.name)))
        show_and_record(configuration, [(facts, verdict)], language)
    except Exception as error:  # never crash the editor
        name = asset.get_path_name().rpartition(".")[2]
        unreal.log_error(notice("imported", language, detail=printable(name)))
        log_problem(error, language)


@unreal.uclass()
class ImportedAssetValidator(unreal.EditorValidatorBase):
    """Fail Data Validation for violations; the editor runs it after saving, but not before a commit with Git."""

    @unreal.ufunction(override=True)
    def k2_can_validate_asset(self, asset: Any) -> bool:
        try:
            return _identify(asset) is not None
        except Exception:
            return True  # so that the validation itself reports the problem

    @unreal.ufunction(override=True)
    def k2_validate_loaded_asset(self, asset: Any) -> Any:
        language = message_language()
        try:
            judged = _judge(asset)
        except Exception as error:
            log_problem(error, language)
            self.asset_fails(asset, problem_line(error, language))
            return self.get_validation_result()
        failed = False
        if judged is not None:
            _, facts, verdict = judged
            for finding in verdict.findings:
                line = format_line(finding, facts, language)
                if finding.severity is Severity.ERROR:
                    failed = True
                    self.asset_fails(asset, line)
                else:
                    self.asset_warning(asset, line)
        if not failed:
            self.asset_passes(asset)
        return self.get_validation_result()
