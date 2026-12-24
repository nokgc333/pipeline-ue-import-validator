"""Load the whole configuration and judge one asset with every configured check."""

import os
from dataclasses import dataclass, replace
from datetime import date

import pipeline_init
from pipeline_init.config.rulesets import RulesetError

from .core.geometry import check_size, check_triangles
from .core.mesh import check_collision, check_lods, check_material_slots
from .core.model import AssetFacts, Finding, Limits, Stage, Verdict
from .core.naming import check_name
from .core.texture import check_power_of_two, check_texture_size
from .resolution import apply_exceptions, apply_severities, is_excluded, resolve_limits
from .settings import Settings, load_settings
from .unreal_config import UnrealConfig, load_unreal_config

_LIMIT_CHECKS = (
    check_size,
    check_triangles,
    check_lods,
    check_collision,
    check_material_slots,
    check_texture_size,
    check_power_of_two,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Configuration:
    """Hold everything read from one project; load it again for every import.

    today is the local date of loading, which decides whether an exception has expired.
    """

    project: pipeline_init.Project
    settings: Settings
    unreal: UnrealConfig
    today: date


def load_configuration(start: str | os.PathLike[str]) -> Configuration | None:
    """Return None when the project has no tool table, which means that nothing is checked.

    Raise PipelineInitError, or its subclass SettingsError, for missing or invalid files. Rarer
    errors from reading them, such as PermissionError, are not converted: callers must treat any
    exception as a failed check, never as a pass.
    """
    project = pipeline_init.load(start)
    settings = load_settings(project)
    if settings is None:
        return None
    return Configuration(
        project=project,
        settings=settings,
        unreal=load_unreal_config(project),
        today=date.today(),
    )


def is_checked(facts: AssetFacts, configuration: Configuration) -> bool:
    """Return whether any rule is set for an asset that is not excluded.

    Limits that only qualify another limit do not check anything on their own.
    """
    settings = configuration.settings
    if settings.new_asset is not None and facts.kind in configuration.unreal.prefixes:
        return True
    limits = resolve_limits(settings, facts.kind, facts.path)
    bare = replace(limits, lod_required_above_triangles=None, allow_complex_as_simple=False)
    return bare != Limits()


def _source_asset(project: pipeline_init.Project, source: str | None) -> str | None:
    """Return the asset token of a source name, or None when the ruleset does not give one."""
    if source is None:
        return None
    try:
        return project.parse(source).get("asset")
    except (pipeline_init.NameMismatchError, RulesetError, UnicodeError):
        return None


def _unknown_findings(facts: AssetFacts, verdict: Verdict, settings: Settings) -> Verdict:
    """Add one UIV-X002 for each undecided rule, named in limit, and keep it undecided."""
    unknown = tuple(
        Finding(
            rule_id="UIV-X002",
            severity=settings.on_unknown,
            path=facts.path,
            measured=None,
            limit=rule_id,
        )
        for rule_id in verdict.undetermined
    )
    return Verdict(verdict.findings + unknown, verdict.undetermined)


def evaluate(facts: AssetFacts, configuration: Configuration) -> Verdict:
    """Combine every configured check for one asset into a single verdict.

    Assets that are excluded or have no rule return an empty verdict. Before creation, undecided
    rules are only listed. After creation there is no later chance to measure, so each also
    becomes a UIV-X002 finding with the on_unknown severity; the outcome is then never a pass.
    """
    settings = configuration.settings
    if is_excluded(configuration.project, settings, facts.path):
        return Verdict()
    if not is_checked(facts, configuration):
        return Verdict()
    limits = resolve_limits(settings, facts.kind, facts.path)
    verdicts = [check(facts, limits) for check in _LIMIT_CHECKS]
    if settings.new_asset is not None:
        base = _source_asset(configuration.project, facts.source)
        verdicts.append(check_name(facts, configuration.unreal.prefixes, base))
    verdict = Verdict(
        tuple(finding for one in verdicts for finding in one.findings),
        tuple(rule_id for one in verdicts for rule_id in one.undetermined),
    )
    verdict = apply_exceptions(verdict, settings, facts.path, configuration.today)
    verdict = apply_severities(verdict, settings)
    if facts.stage is Stage.POST_CREATION:
        verdict = _unknown_findings(facts, verdict, settings)
    return verdict
