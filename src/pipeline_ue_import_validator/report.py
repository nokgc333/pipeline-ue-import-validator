"""Write findings in the pipeline-report format that pipeline-init defines."""

import json
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .core.model import AssetFacts, Verdict
from .messages import describe, printable

FOLDER = "Saved/PipelineReports/ue-import-validator"
KEPT_REPORTS = 100
_MAX_NUMBER = 9999
_OWN_NAME = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9]{4}\.json")


def _utc(now: datetime) -> datetime:
    if now.tzinfo is None:
        raise ValueError("expected a time with a time zone")
    return now.astimezone(UTC)


def build_report(
    results: Iterable[tuple[AssetFacts, Verdict]], *, project: str, now: datetime
) -> dict[str, object]:
    """Return one report for the assets of an import, always in English.

    The format has no place for undecided rules, so before creation they are not included.
    """
    findings = []
    for facts, verdict in results:
        source = f" Source: {printable(facts.source, None)}" if facts.source else ""
        for finding in verdict.findings:
            message = describe(finding, facts, "en")
            findings.append(
                {
                    "rule_id": finding.rule_id,
                    "severity": finding.severity.value,
                    "path": finding.path,
                    "message": message.text + source,
                    "suggestion": message.remedy,
                    "baselined": False,
                }
            )
    findings.sort(key=lambda item: (item["rule_id"], item["path"]))
    severities = [item["severity"] for item in findings]
    return {
        "format": "pipeline-report",
        "version": "1.0",
        "tool": "pipeline-ue-import-validator",
        "tool_version": __version__,
        "project": project,
        "created_at": _utc(now).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": {
            "error": severities.count("error"),
            "warning": severities.count("warning"),
            "baselined": 0,
        },
        "findings": findings,
    }


def write_report(root: Path, report: Mapping[str, object], now: datetime) -> Path:
    """Create a new file under FOLDER and return its path; raise OSError when that fails.

    Existing files are never overwritten. Afterwards, the oldest files with this tool's name
    pattern are removed until KEPT_REPORTS remain; the new file always stays.
    """
    stamp = _utc(now).strftime("%Y%m%dT%H%M%SZ")
    content = json.dumps(report, indent=2) + "\n"
    folder = root / FOLDER
    if not folder.resolve().is_relative_to(root.resolve()):
        raise OSError(f"{folder} leads outside the project")
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(1, _MAX_NUMBER + 1):
        path = folder / f"{stamp}-{number:04}.json"
        try:
            stream = path.open("x", encoding="ascii", newline="\n")
        except FileExistsError:
            continue
        try:
            with stream:
                stream.write(content)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        _remove_old(folder, path)
        return path
    raise FileExistsError(f"{folder} has too many reports for {stamp}")


def _remove_old(folder: Path, newest: Path) -> None:
    own = sorted(
        path
        for path in folder.iterdir()
        if path != newest
        and _OWN_NAME.fullmatch(path.name)
        and path.is_file()
        and not path.is_symlink()
    )
    for path in own[: max(0, len(own) - (KEPT_REPORTS - 1))]:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            continue  # still open elsewhere; the next report tries again
