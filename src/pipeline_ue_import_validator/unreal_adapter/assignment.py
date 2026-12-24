"""Give new assets their correct names. Not verified in a real engine yet.

The engine does not tell a pipeline whether it runs for a reimport. If the folder already has an
asset from the same source file, it may be one. The engine then restores the name of the existing
asset after the pipelines (UE 5.1 ``InterchangeTaskCreateAsset.cpp``), so that an assigned name
has no effect, but judging the name here could stop a correct asset.
"""

import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

import unreal

from ..core.model import Finding, Severity, Verdict
from ..evaluation import Configuration
from ..messages import Language, notice, printable
from ..resolution import apply_severities, is_excluded
from .nodes import Candidate, base_name

_SOURCE = re.compile(r'"RelativeFilename"\s*:\s*"([^"]*)"')
_NAME_RULES = {"UIV-N001", "UIV-N002"}


def _sources(data: Any) -> set[str]:
    """Return the names of the source files that the registry knows for an asset."""
    tag = unreal.AssetRegistryHelpers.get_tag_value(data, "AssetImportData")
    return {base_name(source).lower() for source in _SOURCE.findall(tag or "")}


class Destination:
    """Remember which names the folders of one import have; names are not case-sensitive."""

    def __init__(self, files: Sequence[str]) -> None:
        self._files = {base_name(name).lower() for name in files}
        self._folders: dict[str, dict[str, bool]] = {}
        self._registry = unreal.AssetRegistryHelpers.get_asset_registry()
        self._complete = not self._registry.is_loading_assets()

    def _assets(self, folder: str) -> dict[str, bool]:
        """Map each asset name to whether it comes from one of the imported files."""
        if folder not in self._folders:
            self._folders[folder] = {
                str(data.asset_name).lower(): bool(_sources(data) & self._files)
                for data in self._registry.get_assets_by_path(folder) or ()
            }
        return self._folders[folder]

    def may_be_reimport(self, folder: str) -> bool:
        return not self._complete or any(self._assets(folder).values())

    def is_free(self, folder: str, name: str) -> bool:
        """Return whether no other asset has the name; one from the same file is replaced."""
        return self._complete and self._assets(folder).get(name.lower(), True)


def _key(candidate: Candidate) -> tuple[str, str]:
    return candidate.folder.lower(), candidate.facts.name.lower()


def judge_names(
    results: Sequence[tuple[Candidate, Verdict]],
    files: Sequence[str],
    configuration: Configuration,
) -> tuple[list[Verdict], list[Candidate]]:
    """Return the verdicts with settled names, and the candidates that can be renamed."""
    destination = Destination(files)
    names = Counter(_key(candidate) for candidate, _ in results)
    verdicts: list[Verdict] = []
    renamed: list[Candidate] = []
    for candidate, verdict in results:
        facts = candidate.facts
        if is_excluded(configuration.project, configuration.settings, facts.path):
            verdicts.append(verdict)
            continue
        reimport = destination.may_be_reimport(candidate.folder)
        if reimport:
            verdict = _without_names(verdict)
        if facts.name != candidate.name:
            free = destination.is_free(candidate.folder, facts.name)
            if free and names[_key(candidate)] == 1:
                renamed.append(candidate)
            elif not reimport:
                taken = Finding(
                    rule_id="UIV-N001",
                    severity=Severity.ERROR,
                    path=facts.path,
                    measured=candidate.name,
                    limit=facts.name,
                )
                added = apply_severities(Verdict((taken,)), configuration.settings)
                verdict = Verdict(verdict.findings + added.findings, verdict.undetermined)
        verdicts.append(verdict)
    return verdicts, renamed


def _without_names(verdict: Verdict) -> Verdict:
    """Leave names undecided: the check after creation judges the final name."""
    return Verdict(
        tuple(finding for finding in verdict.findings if finding.rule_id not in _NAME_RULES),
        (*verdict.undetermined, *(f.rule_id for f in verdict.findings if f.rule_id in _NAME_RULES)),
    )


def assign_names(candidates: Sequence[Candidate], language: Language) -> None:
    """Set the names, and raise RuntimeError if the engine refuses one."""
    for candidate in candidates:
        name = candidate.facts.name
        if not candidate.node.set_asset_name(name):
            raise RuntimeError(f"the name {name} could not be assigned")
    for candidate in candidates:
        detail = f"{printable(candidate.name)} -> {printable(candidate.facts.name)}"
        unreal.log(notice("assigned", language, detail=detail))
