"""Show the configuration and judge asset facts from a terminal, without Unreal Engine."""

import argparse
import json
import os
import sys
import warnings
from collections import Counter
from collections.abc import Iterator, Sequence
from enum import IntEnum
from typing import TextIO

from pipeline_init.errors import PipelineInitError

from . import __version__
from .core.model import AssetFacts, Outcome, Stage, Verdict
from .evaluation import Configuration, evaluate, load_configuration
from .facts import FactsError, load_facts
from .messages import Language, format_line, printable, resolve_language
from .settings import LimitValues, limit_key

PROGRAM = "pipeline-ue-import-validator"


class ExitCode(IntEnum):
    PASS = 0
    VIOLATION = 1
    USAGE = 2
    CONFIGURATION = 3
    INTERNAL = 5


def _write(stream: TextIO, lines: Sequence[str]) -> None:
    """Escape what the stream cannot encode, such as Japanese on a Western Windows console."""
    encoding = stream.encoding or "utf-8"
    text = "".join(f"{line}\n" for line in lines)
    stream.write(text.encode(encoding, "backslashreplace").decode(encoding))
    stream.flush()


def _language(stream: TextIO) -> Language:
    """Prefer English over a page of escapes when the stream has no Japanese characters."""
    try:
        "停止".encode(stream.encoding or "utf-8")
    except UnicodeEncodeError:
        return "en"
    return resolve_language(os.environ, sys.platform)


def _limit_lines(limits: LimitValues, prefix: str = "") -> Iterator[str]:
    for kind, values in limits.items():
        for name, value in values.items():
            yield f"{prefix}{kind}.{limit_key(kind, name)}: {json.dumps(value)}"


def _config_lines(configuration: Configuration) -> Iterator[str]:
    """Yield every value that applies, with the key names of pipeline.toml."""
    settings, unreal = configuration.settings, configuration.unreal
    yield f"file: {settings.source}"
    yield f"content_root: {unreal.content_root}"
    yield f"on_unknown: {settings.on_unknown}"
    yield f"naming.new_asset: {settings.new_asset or 'not checked'}"
    for kind, prefix in unreal.prefixes.items():
        yield f"prefix.{kind}: {prefix}"
    for index, path in enumerate(settings.exclude):
        yield f"exclude[{index}]: {path}"
    for rule_id, severity in settings.severity.items():
        yield f"severity.{rule_id}: {severity}"
    yield from _limit_lines(settings.limits)
    for index, override in enumerate(settings.overrides):
        yield f"overrides[{index}].path: {override.path}"
        yield from _limit_lines(override.limits, f"overrides[{index}].")


def _result_lines(
    results: Sequence[tuple[AssetFacts, Verdict]], language: Language
) -> Iterator[str]:
    for facts, verdict in results:
        for finding in verdict.findings:
            yield format_line(finding, facts, language)
        if facts.stage is Stage.PRE_CREATION:  # after creation, UIV-X002 findings say this
            later = "decided after creation" if language == "en" else "作成後に判定します"
            for rule_id in verdict.undetermined:
                yield f"UNDETERMINED {rule_id} {printable(facts.name)}: {later}"
    count = Counter(verdict.outcome for _, verdict in results)
    blocked, unknown, passed = (
        count[outcome] for outcome in (Outcome.BLOCK, Outcome.UNDETERMINED, Outcome.PASS)
    )
    if language == "en":
        yield f"Assets: {len(results)} ({blocked} blocked, {unknown} undetermined, {passed} passed)"
    else:
        yield f"アセット: {len(results)}件 (停止 {blocked}, 判定不能 {unknown}, 合格 {passed})"


def _run(arguments: argparse.Namespace) -> ExitCode:
    """Finish every judgement before the first output, so that an error never follows a result."""
    assets = load_facts(arguments.file) if arguments.command == "check-facts" else ()
    configuration = load_configuration(arguments.project)
    if configuration is None:
        reason = "WARNING pipeline.toml has no [tool.ue-import-validator] table: nothing is checked"
        _write(sys.stderr, [reason])
        return ExitCode.PASS
    if not assets:
        _write(sys.stdout, [printable(line, None) for line in _config_lines(configuration)])
        return ExitCode.PASS
    results = [(facts, evaluate(facts, configuration)) for facts in assets]
    _write(sys.stdout, list(_result_lines(results, _language(sys.stdout))))
    blocked = any(verdict.outcome is Outcome.BLOCK for _, verdict in results)
    return ExitCode.VIOLATION if blocked else ExitCode.PASS


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Judge Unreal Engine assets by the rules in pipeline.toml.",
        epilog="Exit codes: 0 pass, 1 violation, 2 usage, 3 configuration, 5 internal error.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser("config", help="show the settings that apply")
    config.add_argument(
        "project", nargs="?", default=".", metavar="PATH", help="a folder in the project"
    )
    check = commands.add_parser("check-facts", help="judge the assets described in a JSON file")
    check.add_argument("file", metavar="FILE", help="a ue-import-facts JSON file")
    check.add_argument(
        "--project", default=".", metavar="PATH", help="a folder in the project (default: here)"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command and return its exit code; argparse itself exits for usage and help."""
    arguments = _parser().parse_args(argv)

    def show(message: Warning | str, *_: object, **__: object) -> None:
        _write(sys.stderr, [printable(f"WARNING {message}", None)])

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.showwarning = show
            return _run(arguments)
    except PipelineInitError as error:
        _write(sys.stderr, [printable(f"ERROR {error}", None)])
        return ExitCode.USAGE if isinstance(error, FactsError) else ExitCode.CONFIGURATION
    except Exception as error:
        # Unexpected problems must not look like a pass or like a violation.
        reason = f"ERROR internal error: {type(error).__name__}: {error}"
        _write(sys.stderr, [printable(reason, None)])
        return ExitCode.INTERNAL
