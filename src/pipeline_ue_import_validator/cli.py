"""Show the configuration, and judge asset facts or saved assets from a terminal."""

import argparse
import errno
import json
import os
import sys
import warnings
from collections import Counter
from collections.abc import Iterator, Sequence
from enum import IntEnum
from pathlib import Path
from typing import TextIO

from pipeline_init.errors import PipelineInitError

from . import __version__
from .core.model import AssetFacts, Outcome, Stage, Verdict
from .engine_check import EngineCheckError, SavedResult, check_in_engine, staged_assets
from .evaluation import Configuration, evaluate, is_checked, load_configuration
from .facts import FactsError, load_facts
from .messages import Language, format_line, notice, printable, resolve_language
from .resolution import is_excluded, ruleset_exclusions, size_conflicts
from .settings import DISABLE_VARIABLE, LimitValues, limit_key

PROGRAM = "pipeline-ue-import-validator"
_NOTHING_CHECKED = (
    "WARNING pipeline.toml has no [tool.ue-import-validator] table: nothing is checked"
)
_REASONS: dict[str, dict[Language, str]] = {
    "excluded": {"en": "excluded", "ja": "検査の対象外です"},
    "no rule": {
        "en": "no rule is set for this kind and path",
        "ja": "当てはまる規則の設定がありません",
    },
    "submodule": {
        "en": "a submodule must check its own commits",
        "ja": "サブモジュールは、その中のコミットで検査してください",
    },
    "elsewhere": {
        "en": "only assets below Content are checked",
        "ja": "Contentの中のアセットだけを検査します",
    },
}


class ExitCode(IntEnum):
    PASS = 0
    VIOLATION = 1
    USAGE = 2
    CONFIGURATION = 3
    INTERNAL = 5
    NOT_CHECKED = 6  # 4 is a conflict in pipeline-init, whose codes are the same


def _write(stream: TextIO | None, lines: Sequence[str]) -> None:
    """Escape what the stream cannot encode, such as Japanese on a Western Windows console.

    A closed stream or a reader that has gone away must not change the exit code.
    """
    if stream is None:
        return
    encoding = stream.encoding or "utf-8"
    text = "".join(f"{line}\n" for line in lines)
    try:
        stream.write(text.encode(encoding, "backslashreplace").decode(encoding))
        stream.flush()
    except OSError as error:
        if error.errno not in (errno.EPIPE, errno.EINVAL):  # Windows uses EINVAL for a broken pipe
            raise
        nowhere = os.open(os.devnull, os.O_WRONLY)  # or Python fails again when it exits
        os.dup2(nowhere, stream.fileno())
        os.close(nowhere)


def _language(stream: TextIO | None) -> Language:
    """Prefer English over a page of escapes when the stream has no Japanese characters."""
    try:
        "停止".encode((stream and stream.encoding) or "utf-8")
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
    for index, path in enumerate(ruleset_exclusions(configuration.project)):
        yield f"ruleset.exclude[{index}]: {path}"
    for index, path in enumerate(settings.exclude):
        yield f"exclude[{index}]: {path}"
    for rule_id, severity in settings.severity.items():
        yield f"severity.{rule_id}: {severity}"
    yield from _limit_lines(settings.limits)
    for index, override in enumerate(settings.overrides):
        yield f"overrides[{index}].path: {override.path}"
        yield from _limit_lines(override.limits, f"overrides[{index}].")
    for index, item in enumerate(settings.exceptions):
        state = f"until {item.expires}" if item.expires else "no end date"
        if item.missing:
            state = f"no effect: {', '.join(item.missing)} missing"
        elif item.is_expired(configuration.today):
            state += ", expired"
        yield f"exceptions[{index}]: {item.rule} {item.path} ({state})"


def _unchecked_reason(
    facts: AssetFacts, configuration: Configuration, language: Language
) -> str | None:
    """Explain why no rule looked at the asset, so that it is never shown as passed."""
    if is_excluded(configuration.project, configuration.settings, facts.path):
        return _REASONS["excluded"][language]
    return None if is_checked(facts, configuration) else _REASONS["no rule"][language]


def _summary(count: Counter[Outcome | None], language: Language) -> str:
    blocked, unknown = count[Outcome.BLOCK], count[Outcome.UNDETERMINED]
    passed, unchecked = count[Outcome.PASS], count[None]
    if language == "en":
        return (
            f"Assets: {count.total()} ({blocked} blocked, {unknown} undetermined, "
            f"{passed} passed, {unchecked} not checked)"
        )
    return (
        f"アセット: {count.total()}件 (停止 {blocked}, 判定不能 {unknown}, "
        f"合格 {passed}, 検査なし {unchecked})"
    )


def _result_lines(
    results: Sequence[tuple[AssetFacts, Verdict]], configuration: Configuration, language: Language
) -> Iterator[str]:
    count: Counter[Outcome | None] = Counter()  # None counts the assets that were not checked
    for facts, verdict in results:
        reason = _unchecked_reason(facts, configuration, language)
        count[None if reason else verdict.outcome] += 1
        if reason:
            yield f"NOT CHECKED {printable(facts.name)}: {reason}"
        for finding in verdict.findings:
            yield format_line(finding, facts, language)
        if facts.stage is Stage.PRE_CREATION:  # after creation, UIV-X002 findings say this
            later = "decided after creation" if language == "en" else "作成後に判定します"
            for rule_id in verdict.undetermined:
                yield f"UNDETERMINED {rule_id} {printable(facts.name)}: {later}"
    yield _summary(count, language)


def _asset_paths(files: Sequence[str], project: Path) -> list[str]:
    """Return the project-relative paths of existing asset files, or raise ValueError."""
    paths = []
    for file in files:
        path = Path(file)
        path = path.parent.resolve() / path.name  # a link itself is an asset of the project
        if path.suffix.lower() != ".uasset" or not path.is_file():
            raise ValueError(f"{file}: not an existing .uasset file")
        if not path.is_relative_to(project):
            raise ValueError(f"{file}: not in the project {project}")
        paths.append(path.relative_to(project).as_posix())
    return list(dict.fromkeys(paths))


def _skip_reason(path: str, configuration: Configuration, language: Language) -> str | None:
    """Explain why the engine need not load an asset file."""
    folders = path.split("/")
    # Actors that the engine saves in files of their own are parts of a level.
    if folders[0].lower() != "content" or "".join(folders[1:2]).startswith("__External"):
        return _REASONS["elsewhere"][language]
    if is_excluded(configuration.project, configuration.settings, path):
        return _REASONS["excluded"][language]
    if not path.lower().endswith(".uasset"):
        return _REASONS["submodule"][language]
    return None


def _check_assets(arguments: argparse.Namespace) -> ExitCode:
    """Check saved assets with the engine; whatever cannot be checked is never a pass."""
    project, editor = Path(arguments.project).resolve(), Path(arguments.editor)
    language = _language(sys.stdout)
    try:
        project_files = sorted(project.glob("*.uproject"))
        if len(project_files) != 1:
            raise ValueError(f"{project}: must have exactly one .uproject file")
        if not editor.is_file():
            raise ValueError(f"{editor}: not an existing file")
        paths = _asset_paths(arguments.files, project)
    except ValueError as error:
        _write(sys.stderr, [printable(f"ERROR {error}", None)])
        return ExitCode.USAGE
    if os.environ.get(DISABLE_VARIABLE) == "1":
        _write(sys.stderr, [notice("disabled", language, detail=DISABLE_VARIABLE)])
        return ExitCode.PASS
    configuration = load_configuration(project)
    if configuration is None:
        _write(sys.stderr, [_NOTHING_CHECKED])
        return ExitCode.PASS
    if arguments.staged:
        paths = staged_assets(project)
    lines: list[str] = []
    count: Counter[Outcome | None] = Counter()
    wanted = []
    for path in paths:
        if reason := _skip_reason(path, configuration, language):
            count[None] += 1
            lines.append(f"NOT CHECKED {printable(path, None)}: {reason}")
        else:
            wanted.append(path)
    results: list[SavedResult] = []
    if wanted:
        results = check_in_engine(
            editor.resolve(),
            project_files[0],
            wanted,
            timeout=arguments.timeout,
            environment={**os.environ, "PIPELINE_INIT_LANG": language},
        )
    for result in results:
        if result.outcome == "unchecked":
            count[None] += 1
            reason = _REASONS["no rule"][language]
            lines.append(f"NOT CHECKED {printable(result.path, None)}: {reason}")
        else:
            failed = result.outcome == "error"
            count[Outcome.UNDETERMINED if failed else Outcome(result.outcome)] += 1
        lines += [printable(line, None) for line in result.lines]
    _write(sys.stdout, [*lines, _summary(count, language)])
    if any(result.outcome == "error" for result in results):
        return ExitCode.NOT_CHECKED
    return ExitCode.VIOLATION if count[Outcome.BLOCK] else ExitCode.PASS


def _run(arguments: argparse.Namespace) -> ExitCode:
    """Finish every judgement before the first output, so that an error never follows a result."""
    if not os.path.isdir(arguments.project):  # the search for pipeline.toml would use a parent
        _write(sys.stderr, [printable(f"ERROR {arguments.project}: not an existing folder", None)])
        return ExitCode.USAGE
    if arguments.command == "check-assets":
        return _check_assets(arguments)
    assets = load_facts(arguments.file) if arguments.command == "check-facts" else ()
    configuration = load_configuration(arguments.project)
    if configuration is None:
        _write(sys.stderr, [_NOTHING_CHECKED])
        return ExitCode.PASS
    if not assets:
        _write(sys.stdout, [printable(line, None) for line in _config_lines(configuration)])
        for key in size_conflicts(configuration.settings):
            reason = "min_size_cm is above max_size_cm unless another override also matches"
            _write(sys.stderr, [printable(f"WARNING {key}: {reason}", None)])
        return ExitCode.PASS
    results = [(facts, evaluate(facts, configuration)) for facts in assets]
    _write(sys.stdout, list(_result_lines(results, configuration, _language(sys.stdout))))
    blocked = any(verdict.outcome is Outcome.BLOCK for _, verdict in results)
    return ExitCode.VIOLATION if blocked else ExitCode.PASS


def _seconds(text: str) -> float:
    """Accept only a positive number of at most some days."""
    value = float(text)
    if not 0 < value < 1e6:
        raise ValueError
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Judge Unreal Engine assets by the rules in pipeline.toml.",
        epilog="Exit codes: 0 no error, 1 blocked asset, 2 usage, 3 settings, "
        "5 internal error, "
        "6 could not be checked.",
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
    saved = commands.add_parser(
        "check-assets", help="check saved assets with Unreal Engine, for example before a commit"
    )
    chosen = saved.add_mutually_exclusive_group(required=True)
    chosen.add_argument("files", nargs="*", default=[], metavar="FILE", help="a .uasset file")
    chosen.add_argument(
        "--staged", action="store_true", help="the asset files that the next Git commit changes"
    )
    saved.add_argument(
        "--editor", required=True, metavar="PATH", help="the program UnrealEditor-Cmd"
    )
    saved.add_argument(
        "--project", default=".", metavar="PATH", help="the Unreal project folder (default: here)"
    )
    saved.add_argument(
        "--timeout", type=_seconds, default=600, metavar="SECONDS", help="default: 600"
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
    except EngineCheckError as error:
        _write(sys.stderr, [printable(f"ERROR {error}", None)])
        return ExitCode.NOT_CHECKED
    except PipelineInitError as error:
        _write(sys.stderr, [printable(f"ERROR {error}", None)])
        return ExitCode.USAGE if isinstance(error, FactsError) else ExitCode.CONFIGURATION
    except Exception as error:
        # Unexpected problems must not look like a pass or like a violation.
        reason = f"ERROR internal error: {type(error).__name__}: {error}"
        _write(sys.stderr, [printable(reason, None)])
        return ExitCode.INTERNAL
