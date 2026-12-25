"""Give new assets their correct names. Not verified in a real engine yet.

The engine does not tell a pipeline whether it runs for a reimport. If the folder already has an
asset from a similar source file, it may be one. The engine then restores the name of the existing
asset after the pipelines (UE 5.1 ``InterchangeTaskCreateAsset.cpp``), so that an assigned name
has no effect, but judging the name here could stop a correct asset.
"""

import os
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, TypeAlias

import unreal

from ..core.model import Finding, Severity, Verdict
from ..evaluation import Configuration, source_asset
from ..messages import Language, notice, printable
from ..resolution import apply_severities, is_excluded
from .host import project_folder
from .nodes import Candidate, base_name

_SOURCE = re.compile(r'"RelativeFilename"\s*:\s*"([^"]*)"')
_NAME_RULES = {"UIV-N001", "UIV-N002"}
# The engine replaces these characters in names (UE 5.1 ``NameTypes.h``).
_REPLACED = str.maketrans(dict.fromkeys("\"' ,/.:|&!~\n\r\t@#(){}[]=;^%$`", "_"))
Assignment: TypeAlias = tuple[Candidate, bool]  # and whether it may be a reimport


@dataclass(frozen=True, slots=True)
class _Existing:
    """How an asset in the destination folder relates to the imported files."""

    similar: bool  # the same file name, or the same asset name in it, such as another version
    same: bool  # certainly the same file


def _resolved(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


class Destination:
    """Remember the assets in the folders of one import; names are not case-sensitive."""

    def __init__(self, files: Sequence[str], configuration: Configuration) -> None:
        self._project = configuration.project
        self._files = {_resolved(name) for name in files}
        self._labels = {label for name in files for label in self._labels_of(name)}
        self._folders: dict[str, dict[str, _Existing]] = {}
        self._registry = unreal.AssetRegistryHelpers.get_asset_registry()
        self._complete = not self._registry.is_loading_assets()

    def _labels_of(self, file: str) -> set[str]:
        name = base_name(file)
        asset = source_asset(self._project, name)
        return {name.lower()} | ({f"asset {asset}".lower()} if asset else set())

    def _compare(self, data: Any, folder: str) -> _Existing:
        tag = unreal.AssetRegistryHelpers.get_tag_value(data, "AssetImportData")
        sources = _SOURCE.findall(tag or "")
        # A path is absolute, or relative to the folder of the asset if it is in the project.
        mount, _, rest = folder.strip("/").partition("/")
        start = project_folder() / "Content" / rest if mount == "Game" else None
        paths = {_resolved(os.path.join(start, each) if start else each) for each in sources}
        return _Existing(
            similar=any(self._labels_of(each) & self._labels for each in sources),
            same=bool(paths & self._files),
        )

    def _assets(self, folder: str) -> dict[str, _Existing]:
        if folder not in self._folders:
            self._folders[folder] = {
                str(data.asset_name).lower(): self._compare(data, folder)
                for data in self._registry.get_assets_by_path(folder) or ()
            }
        return self._folders[folder]

    def _is_known(self, folder: str) -> bool:
        """Return whether the registry can answer; the engine replaces characters in folders."""
        return self._complete and all(char.isalnum() or char in "_-/" for char in folder)

    def may_be_reimport(self, candidate: Candidate) -> bool:
        """Look in the import folder too: it is the asset's own folder during a reimport."""
        if not self._is_known(candidate.folder):
            return True
        folders = (candidate.base, candidate.folder)
        return any(each.similar for folder in folders for each in self._assets(folder).values())

    def is_free(self, folder: str, name: str) -> bool:
        """Return whether the name is unused, or its asset certainly comes from the same file."""
        if not self._is_known(folder):
            return False
        existing = self._assets(folder).get(name.lower())
        return existing is None or existing.same


def _keys(candidate: Candidate) -> set[tuple[str, str]]:
    """Return the current and the correct name, because either can be the final one."""
    return {_key(candidate, candidate.name), _key(candidate, candidate.facts.name)}


def _key(candidate: Candidate, name: str) -> tuple[str, str]:
    """Return the place of an asset as the engine writes it."""
    folder = "/".join(part.translate(_REPLACED) for part in candidate.folder.split("/"))
    return folder.lower(), name.translate(_REPLACED).lower()


def judge_names(
    results: Sequence[tuple[Candidate, Verdict]],
    files: Sequence[str],
    configuration: Configuration,
) -> tuple[list[Verdict], list[Assignment]]:
    """Return the verdicts with settled names, and the names that can be assigned."""
    destination = Destination(files, configuration)
    used = Counter(key for candidate, _ in results for key in _keys(candidate))
    verdicts: list[Verdict] = []
    assignments: list[Assignment] = []
    for candidate, verdict in results:
        facts = candidate.facts
        if is_excluded(configuration.project, configuration.settings, facts.path):
            verdicts.append(verdict)
            continue
        reimport = destination.may_be_reimport(candidate)
        if reimport:
            verdict = _without_names(verdict)
        # A name that the engine rewrites is not assigned; UIV-N002 or the later check reports it.
        kept = facts.name == facts.name.translate(_REPLACED)
        if kept and facts.name != candidate.name:
            alone = used[_key(candidate, facts.name)] == 1
            if alone and destination.is_free(candidate.folder, facts.name):
                assignments.append((candidate, reimport))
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
    return verdicts, assignments


def _without_names(verdict: Verdict) -> Verdict:
    """Leave names undecided: the check after creation judges the final name."""
    return Verdict(
        tuple(finding for finding in verdict.findings if finding.rule_id not in _NAME_RULES),
        (*verdict.undetermined, *(f.rule_id for f in verdict.findings if f.rule_id in _NAME_RULES)),
    )


def assign_names(assignments: Sequence[Assignment], language: Language) -> None:
    """Set the names, and raise RuntimeError if the engine refuses one."""
    for candidate, _ in assignments:
        name = candidate.facts.name
        if not candidate.node.set_asset_name(name):
            raise RuntimeError(f"the name {name} could not be assigned")
    for candidate, reimport in assignments:
        detail = f"{printable(candidate.name)} -> {printable(candidate.facts.name)}"
        unreal.log(notice("maybe assigned" if reimport else "assigned", language, detail=detail))
