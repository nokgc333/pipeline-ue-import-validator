"""Show the configuration, and judge asset facts or saved assets from a terminal."""

import argparse
import errno
import json
import os
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from enum import IntEnum
from functools import partial
from pathlib import Path
from typing import TextIO

from pipeline_init.errors import PipelineInitError

from . import __version__
from .core.model import AssetFacts, Outcome, Stage, Verdict
from .engine_check import (
    Engine,
    EngineCheckError,
    SavedResult,
    ask_engine,
    check_in_engine,
    staged_assets,
)
from .evaluation import Configuration, evaluate, is_checked, load_configuration
from .facts import FactsError, load_facts
from .messages import Language, format_line, notice, printable, resolve_language
from .project_setup import (
    ASSET_FILE,
    SETTINGS_FILE,
    SETUP_SCRIPT,
    Plan,
    ProjectState,
    SetupError,
    check_result,
    make_plan,
    read_state,
    restore,
    write_plan,
)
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
_SETUP: dict[str, dict[Language, str]] = {
    "add": {
        "en": "CHANGE {file}: make the pipeline the last one of {lists} lists",
        "ja": "CHANGE {file}: {lists}個の一覧の最後に、このツールのパイプラインを置きます",
    },
    "remove": {
        "en": "CHANGE {file}: take the pipeline out of {lists} lists",
        "ja": "CHANGE {file}: {lists}個の一覧から、このツールのパイプラインを外します",
    },
    "create": {"en": "CREATE {asset}", "ja": "CREATE {asset}"},
    "plan": {
        "en": "Nothing has been changed. Close the editor, then add --write to do this.",
        "ja": "まだ何も変えていません。エディターを閉じてから、--writeを付けて実行してください。",
    },
    "nothing": {"en": "Nothing to change.", "ja": "変えるものはありません。"},
    "blocked": {
        "en": "Nothing has been changed. Solve the problems above first.",
        "ja": "何も変えていません。先に、上の問題を直してください。",
    },
    "restored": {
        "en": "The setup did not work, so {file} is as before.",
        "ja": "うまく設定できなかったので、{file}を元に戻しました。",
    },
    "kept": {
        "en": "{asset} was created and stays. The next setup uses it.",
        "ja": "作成した{asset}は残っています。次のsetupで使います。",
    },
    "backup": {"en": "Backup of the old file: {backup}", "ja": "元のファイルの控え: {backup}"},
    "done": {
        "en": "Done. If the editor was open, restart it before you change its project settings.",
        "ja": "完了しました。エディターを開いていた場合は、設定を変える前に再起動してください。",
    },
    "unused": {
        "en": "{asset} is no longer used. Delete it in the editor if you do not need it.",
        "ja": "{asset}は使われなくなりました。不要なら、エディターで消してください。",
    },
}


class ExitCode(IntEnum):
    PASS = 0
    VIOLATION = 1
    USAGE = 2
    CONFIGURATION = 3
    INTERNAL = 5
    NOT_CHECKED = 6  # 4 is a conflict in pipeline-init, whose codes are the same


class UsageError(Exception):
    """An argument names something that the command cannot use."""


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
    """Return the project-relative paths of existing asset files, or raise UsageError."""
    paths = []
    for file in files:
        path = Path(file)
        path = path.parent.resolve() / path.name  # a link itself is an asset of the project
        if path.suffix.lower() != ".uasset" or not path.is_file():
            raise UsageError(f"{file}: not an existing .uasset file")
        if not path.is_relative_to(project):
            raise UsageError(f"{file}: not in the project {project}")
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


def _engine(arguments: argparse.Namespace, language: Language) -> Engine:
    """Return the engine for the project, or raise UsageError."""
    project, editor = Path(arguments.project).resolve(), Path(arguments.editor)
    project_files = sorted(project.glob("*.uproject"))
    if len(project_files) != 1:
        raise UsageError(f"{project}: must have exactly one .uproject file")
    if not editor.is_file():
        raise UsageError(f"{editor}: not an existing file")
    environment = {**os.environ, "PIPELINE_INIT_LANG": language}
    return Engine(editor.resolve(), project_files[0], arguments.timeout, environment)


def _disabled(language: Language) -> bool:
    """Return whether the checks are switched off, and never let that go unnoticed."""
    if os.environ.get(DISABLE_VARIABLE) != "1":
        return False
    _write(sys.stderr, [notice("disabled", language, detail=DISABLE_VARIABLE)])
    return True


def _show_setup(language: Language, *lines: str, **values: object) -> None:
    """Show lines, each of which is a text or the key of one in the catalog."""
    texts = {"file": SETTINGS_FILE, "asset": ASSET_FILE, **values}
    found = [_SETUP[each][language].format(**texts) if each in _SETUP else each for each in lines]
    _write(sys.stdout, [printable(line, None) for line in found])


def _project_state(engine: Engine, *, create: bool) -> ProjectState:
    return ask_engine(engine, SETUP_SCRIPT, {"create": create}, read_state)


def _change(engine: Engine, plan: Plan, show: Callable[..., None], *, remove: bool) -> bool:
    """Write the plan, and undo it unless the engine then says that everything is right."""
    project = engine.project_file.parent
    problems: list[str] | None = None  # None until the engine has answered again
    written = False
    try:
        if plan.lists:
            backup = write_plan(project, plan)
            written = True
            if backup is not None:
                show("backup", backup=backup)  # before the slow start, which somebody may stop
        problems = check_result(_project_state(engine, create=False), remove=remove)
    finally:
        if problems != []:
            ending = ["kept"] if plan.creates_asset else []
            try:  # first the file, because the output can fail as well
                if written:
                    restore(project, plan)
                    ending.insert(0, "restored")
            finally:
                show(*(problems or []), *ending)
    return not problems


def _set_up(arguments: argparse.Namespace) -> ExitCode:
    """Show or make the changes that connect the checks with the project."""
    language, remove = _language(sys.stdout), arguments.remove
    engine = _engine(arguments, language)
    show = partial(_show_setup, language)
    _disabled(language)  # the project can be prepared anyway
    state = _project_state(engine, create=arguments.write and not remove)
    if not remove:
        show(*state.lines())
        if state.problems(with_gate=False):
            show("blocked")
            return ExitCode.NOT_CHECKED
    plan = make_plan(engine.project_file.parent, state, remove=remove)
    steps = [("remove" if remove else "add")] if plan.lists else []
    steps += ["create"] if plan.creates_asset else []
    if not steps:
        show("nothing")
        return ExitCode.PASS
    show(*steps, lists=plan.lists)
    if not arguments.write:
        show("plan")
        return ExitCode.PASS
    if not _change(engine, plan, show, remove=remove):
        return ExitCode.NOT_CHECKED
    show("done", *(["unused"] if remove and state.asset == "ready" else []))
    return ExitCode.PASS


def _check_assets(arguments: argparse.Namespace) -> ExitCode:
    """Check saved assets with the engine; whatever cannot be checked is never a pass."""
    language = _language(sys.stdout)
    engine = _engine(arguments, language)
    project = engine.project_file.parent
    paths = _asset_paths(arguments.files, project)
    if _disabled(language):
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
        results = check_in_engine(engine, wanted)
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
        raise UsageError(f"{arguments.project}: not an existing folder")
    if arguments.command == "check-assets":
        return _check_assets(arguments)
    if arguments.command == "setup":
        return _set_up(arguments)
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
        "5 internal error, 6 could not be checked or set up.",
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
    setup = commands.add_parser(
        "setup", help="show what must change in the Unreal project so that imports are checked"
    )
    setup.add_argument("--write", action="store_true", help="make the changes")
    setup.add_argument("--remove", action="store_true", help="take the pipeline out again")
    for each in (saved, setup):
        each.add_argument(
            "--editor", required=True, metavar="PATH", help="the program UnrealEditor-Cmd"
        )
        each.add_argument(
            "--project",
            default=".",
            metavar="PATH",
            help="the Unreal project folder (default: here)",
        )
        each.add_argument(
            "--timeout",
            type=_seconds,
            default=600,
            metavar="SECONDS",
            help="for each start of the engine (default: 600)",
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
    except UsageError as error:
        _write(sys.stderr, [printable(f"ERROR {error}", None)])
        return ExitCode.USAGE
    except (EngineCheckError, SetupError) as error:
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
