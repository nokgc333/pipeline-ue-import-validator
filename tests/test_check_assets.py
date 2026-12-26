"""Check saved assets from a terminal. Python plays the engine by running the project file."""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import fake_unreal as fake
from pipeline_ue_import_validator import cli, engine_check
from test_asset_checks import static_mesh

Run = Callable[..., tuple[int, str, str]]
ENGINE = """
import json, os, pathlib, sys
folder = pathlib.Path(os.environ["PIPELINE_UE_IMPORT_VALIDATOR_FOLDER"])
paths = json.loads((folder / "request.json").read_text(encoding="utf-8"))
pathlib.Path("started.json").write_text(json.dumps([sys.argv, os.environ["PIPELINE_INIT_LANG"]]))
results = [{"path": path, "outcome": "pass", "lines": []} for path in paths]
"""
SAVE = '(folder / "result.json").write_text(json.dumps(results), encoding="utf-8")\n'
ROCK = "Content/Props/SM_rock.uasset"


def git(folder: Path, *arguments: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
    subprocess.run(["git", *identity, *arguments], cwd=folder, check=True, capture_output=True)


@pytest.fixture
def run(project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    monkeypatch.setenv("PIPELINE_INIT_LANG", "en")
    monkeypatch.delenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", raising=False)
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.chdir(project)
    save(ROCK)

    def call(*arguments: str, engine: str = ENGINE + SAVE) -> tuple[int, str, str]:
        Path("Game.uproject").write_text(engine, encoding="utf-8")
        code = cli.main(["check-assets", "--editor", sys.executable, *arguments])
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return call


def save(path: str, content: str = "asset") -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(content, encoding="utf-8")


def started() -> bool:
    return Path("started.json").exists()


def test_good_assets_pass(run: Run) -> None:
    assert run(ROCK) == (0, "Assets: 1 (0 blocked, 0 undetermined, 1 passed, 0 not checked)\n", "")
    arguments, language = json.loads(Path("started.json").read_text())
    assert arguments[1] == "-run=pythonscript"
    assert arguments[2] == "-script=check_saved_assets_for_uiv.py"
    assert "-unattended" in arguments
    assert language == "en"


def test_errors_stop(run: Run) -> None:
    change = 'results[0].update(outcome="block", lines=["ERROR UIV-S001 SM_rock: small"])\n'
    code, out, err = run(ROCK, engine=ENGINE + change + SAVE)
    assert (code, err) == (1, "")
    assert out.splitlines() == [
        "ERROR UIV-S001 SM_rock: small",
        "Assets: 1 (1 blocked, 0 undetermined, 0 passed, 0 not checked)",
    ]


@pytest.mark.parametrize(
    ("engine", "words"),
    [
        (ENGINE, "no result"),
        ("raise SystemExit(3)", "no result"),
        (ENGINE + '(folder / "result.json").write_text("{")', "no result"),
        (ENGINE + "results = []\n" + SAVE, "no result"),
        (ENGINE + "results *= 2\n" + SAVE, "no result"),
        (ENGINE + 'results[0]["outcome"] = "fine"\n' + SAVE, "no result"),
        (ENGINE + 'results[0]["path"] = "other"\n' + SAVE, "no result"),
        (ENGINE + 'results[0]["lines"] = [1]\n' + SAVE, "no result"),
        (ENGINE + "results = [1]\n" + SAVE, "no result"),
        (ENGINE + "import time; time.sleep(60)\n" + SAVE, "did not finish within 1 s"),
    ],
)
def test_a_missing_or_wrong_result_never_passes(run: Run, engine: str, words: str) -> None:
    limit = "1" if "sleep" in engine else "60"
    code, out, err = run(ROCK, "--timeout", limit, engine=engine)
    assert (code, out) == (6, "")
    assert words in err


def test_an_asset_that_cannot_be_checked_never_passes(run: Run) -> None:
    change = 'results[0].update(outcome="error", lines=["ERROR cannot be loaded"])\n'
    code, out, _ = run(ROCK, engine=ENGINE + change + SAVE)
    assert code == 6
    assert "ERROR cannot be loaded" in out


def test_errors_from_the_log_are_shown(run: Run) -> None:
    log = (
        "path = sys.argv[-1].partition('=')[2]\n"
        "pathlib.Path(path).write_text('secret\\n[1][2]LogPython: Error: no module\\n')\n"
    )
    _, _, err = run(ROCK, engine=ENGINE + log)
    assert "LogPython: Error: no module" in err
    assert "secret" not in err


def test_an_editor_that_cannot_start(run: Run, project: Path) -> None:
    assert run(ROCK, "--editor", str(project / "missing"))[0] == 2
    Path("text").write_text("no program")
    code, _, err = run(ROCK, "--editor", str(project / "text"))
    assert code == 6
    assert "could not start" in err


@pytest.mark.parametrize(
    "path",
    [
        "Content/__ExternalActors__/Map/A/B/C.uasset",
        "Content/ThirdParty/SM_x.uasset",
        "Plugins/Other/Content/SM_x.uasset",
    ],
)
def test_the_engine_does_not_start_without_need(run: Run, path: str) -> None:
    text = Path("pipeline.toml").read_text(encoding="utf-8")
    changed = re.sub(r"(?m)^exclude = .*$", 'exclude = ["Content/ThirdParty/**"]', text)
    assert "Content/ThirdParty/**" in changed
    Path("pipeline.toml").write_text(changed, encoding="utf-8")
    save(path)
    code, out, err = run(path)
    assert (code, err) == (0, "")
    assert f"NOT CHECKED {path}" in out
    assert not started()


@pytest.mark.parametrize("path", ["Content/missing.uasset", "../x.uasset", "Content/a.txt"])
def test_wrong_files_are_usage_errors(run: Run, path: str) -> None:
    save("Content/a.txt")
    save("../x.uasset")
    assert run(path)[0] == 2
    assert not started()


def test_the_project_must_have_one_project_file(run: Run, project: Path) -> None:
    save("Second.uproject")
    code, _, err = run(ROCK)
    assert code == 2
    assert ".uproject" in err
    assert run(ROCK, "--project", str(project / "missing"))[0] == 2


def test_settings_apply(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", "1")
    code, _, err = run(ROCK)
    assert code == 0
    assert "disabled" in err
    monkeypatch.delenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE")
    text = Path("pipeline.toml").read_text(encoding="utf-8")
    Path("pipeline.toml").write_text(text.partition("[tool.ue-import-validator]")[0])
    code, _, err = run(ROCK)
    assert code == 0
    assert "nothing is checked" in err
    Path("pipeline.toml").write_text("[")
    assert run(ROCK)[0] == 3
    assert not started()


@pytest.mark.parametrize("subfolder", ["", "Game"])
def test_only_staged_assets_are_checked(run: Run, project: Path, subfolder: str) -> None:
    top = project if not subfolder else project.parent
    git(top, "init", "-q")
    name = "Content/Props/SM_日本 語.uasset"
    save(name)
    save("Content/Props/SM_unstaged.uasset")
    save("Content/note.txt")
    git(project, "add", name, "Content/note.txt")
    code, out, _ = run("--staged")
    assert (code, out) == (0, "Assets: 1 (0 blocked, 0 undetermined, 1 passed, 0 not checked)\n")


def test_a_hook_in_a_linked_worktree(
    run: Run, project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: Any
) -> None:
    """There Git gives a hook GIT_DIR, and would take the current folder for the whole tree."""
    top = tmp_path_factory.mktemp("repository")
    git(top, "init", "-q")
    shutil.copytree(project, top / "Game")
    git(top, "add", ".")
    git(top, "commit", "-qm", "x")
    linked = tmp_path_factory.mktemp("linked") / "tree"
    git(top, "worktree", "add", "-q", str(linked))
    monkeypatch.chdir(linked / "Game")
    save(ROCK, "changed")
    git(linked, "add", ".")
    Path("Game.uproject").write_text(ENGINE + SAVE, encoding="utf-8")
    monkeypatch.chdir(linked)
    monkeypatch.setenv("GIT_DIR", str(top / ".git" / "worktrees" / "tree"))
    assert (
        cli.main(["check-assets", "--editor", sys.executable, "--staged", "--project", "Game"]) == 0
    )
    assert (linked / "Game" / "started.json").exists()


def test_a_project_outside_the_repository(run: Run, project: Path, monkeypatch: Any) -> None:
    other = project / "other"
    other.mkdir()
    git(other, "init", "-q")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.chdir(other)
    code = cli.main(["check-assets", "--editor", sys.executable, "--staged", "--project", ".."])
    assert code == 2  # no project file yet
    (project / "Game.uproject").touch()
    code = cli.main(["check-assets", "--editor", sys.executable, "--staged", "--project", ".."])
    assert code == 6


@pytest.mark.parametrize("name", ["Content", "Content/Shared"])
def test_a_changed_submodule_is_shown(run: Run, project: Path, name: str) -> None:
    git(project, "init", "-q")
    module = project / name
    module.mkdir(exist_ok=True)
    git(module, "init", "-q")
    git(module, "commit", "-qm", "x", "--allow-empty")
    git(project, "add", name)
    code, out, _ = run("--staged")
    assert code == 0
    assert out.splitlines()[0] == f"NOT CHECKED {name}: a submodule must check its own commits"
    assert "1 not checked" in out


def test_the_case_of_the_content_folder_does_not_matter(run: Run) -> None:
    save("content/Props/SM_other.uasset")
    assert "1 passed, 0 not checked" in run("content/Props/SM_other.uasset")[1]


def test_nothing_staged(run: Run, project: Path) -> None:
    git(project, "init", "-q")
    git(project, "add", ROCK)
    git(project, "commit", "-qm", "x")
    git(project, "rm", "-q", ROCK)
    assert run("--staged") == (
        0,
        "Assets: 0 (0 blocked, 0 undetermined, 0 passed, 0 not checked)\n",
        "",
    )
    assert not started()


def test_a_staged_file_must_equal_the_saved_file(run: Run, project: Path) -> None:
    """The engine reads the saved file, so it would judge another version than the commit."""
    git(project, "init", "-q")
    git(project, "add", ROCK)
    save(ROCK, "changed")
    code, _, err = run("--staged")
    assert code == 6
    assert ROCK in err
    assert "stage" in err
    assert not started()


def test_staged_needs_a_repository(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(Path.cwd().parent))
    code, _, err = run("--staged")
    assert code == 6
    assert "Git" in err
    monkeypatch.setenv("PATH", "")
    assert run("--staged")[0] == 6


def test_files_and_staged_exclude_each_other(run: Run) -> None:
    for arguments in ((), (ROCK, "--staged")):
        with pytest.raises(SystemExit) as stop:
            run(*arguments)
        assert stop.value.code == 2


def test_windows_gets_quotes_after_the_equals_sign() -> None:
    """The engine splits its raw command line itself, so quotes around a whole option fail."""
    words = (Path("a b/Editor"), Path("c d/G.uproject"), "x.py", Path("e f/engine.log"))
    line = engine_check.command(*words, platform="win32")
    assert isinstance(line, str)
    assert line.startswith(f'"{words[0]}" "{words[1]}" -run=pythonscript -script=x.py ')
    assert line.endswith(f'-abslog="{words[3]}"')
    parts = engine_check.command(*words, platform="darwin")
    assert parts[0] == str(words[0])
    assert parts[-1] == f"-abslog={words[3]}"


@pytest.fixture
def inside(
    engine: tuple[ModuleType, list[tuple[str, str]]],
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., list[dict[str, object]]]:
    """Run the part inside the engine for paths and return its results."""
    folder = tmp_path_factory.mktemp("exchange")
    monkeypatch.setenv(engine_check.FOLDER_VARIABLE, str(folder))

    def call(*paths: str) -> list[dict[str, object]]:
        from pipeline_ue_import_validator.unreal_adapter.saved_assets import run

        (folder / engine_check.REQUEST).write_text(json.dumps(paths), encoding="utf-8")
        run()
        answer = json.loads((folder / engine_check.RESULT).read_text(encoding="utf-8"))
        results = engine_check.read_results(answer, paths)
        assert results is not None
        return [{"outcome": each.outcome, "lines": each.lines} for each in results]

    return call


def test_the_engine_part_judges_saved_assets(
    inside: Callable[..., list[dict[str, object]]],
    engine: tuple[ModuleType, list[tuple[str, str]]],
) -> None:
    module, _ = engine
    module.assets.update(
        {
            "/Game/Props/SM_rock": static_mesh(),
            "/Game/Props/SM_tiny": static_mesh("/Game/Props/SM_tiny", size=(0.1, 0.1, 0.1)),
            "/Game/Props/BP_x": fake.Object("/Game/Props/BP_x"),
            "/Game/Props/SM_bad": static_mesh("/Game/Props/SM_bad", static_materials=None),
        }
    )
    names = ("SM_rock", "SM_tiny", "BP_x", "SM_bad", "SM_gone")
    results = inside(*(f"Content/Props/{name}.uasset" for name in names))
    assert [each["outcome"] for each in results] == ["pass", "block", "unchecked", "error", "error"]
    assert "UIV-S001 SM_tiny" in str(results[1]["lines"])
    assert "SM_gone" in str(results[4]["lines"])


def test_kinds_without_rules_are_not_counted_as_passed(run: Run) -> None:
    change = 'results[0]["outcome"] = "unchecked"\n'
    code, out, _ = run(ROCK, engine=ENGINE + change + SAVE)
    assert code == 0
    assert out.splitlines() == [
        f"NOT CHECKED {ROCK}: no rule is set for this kind and path",
        "Assets: 1 (0 blocked, 0 undetermined, 0 passed, 1 not checked)",
    ]


@pytest.mark.parametrize("seconds", ["0", "-1", "nan", "inf", "x"])
def test_the_time_limit_must_be_a_positive_number(run: Run, seconds: str) -> None:
    with pytest.raises(SystemExit) as stop:
        run(ROCK, "--timeout", seconds)
    assert stop.value.code == 2


def test_only_passing_kinds_need_no_report(
    inside: Callable[..., list[dict[str, object]]], project: Path
) -> None:
    assert inside("Content/SM_gone.uasset")[0]["outcome"] == "error"
    assert not (project / "Saved").exists()
