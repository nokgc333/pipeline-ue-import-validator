"""Set up a project. The fake engine runs the real engine part of the tool in this process."""

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import fake_unreal as fake
from pipeline_ue_import_validator import cli, engine_check, project_setup
from pipeline_ue_import_validator.unreal_ini import SECTION, pipeline_stacks, read_settings
from test_diagnosis import DEFAULT, stacks

CONTENT = stacks(Assets=[DEFAULT], Textures=[DEFAULT, "/I/T.T"])
SCENE = stacks(Scene=[DEFAULT])
BASE = {"ContentImportSettings": CONTENT, "SceneImportSettings": SCENE}
START = b"[Other]\r\nA=1\r\n"
INI = "Config/DefaultEngine.ini"


class Game:
    """Run commands in one project, with a fake engine that reads the settings file."""

    def __init__(
        self, module: ModuleType, project: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.module: Any = module
        self.project, self.capsys = project, capsys
        self.ini = project / INI
        self.requests: list[bool] = []
        self.before: Callable[[int], None] = lambda number: None

    def start(self, command: Any, *, env: dict[str, str], **_: Any) -> None:
        folder = Path(env[engine_check.FOLDER_VARIABLE])
        assert "-script=set_up_project_for_uiv.py" in command
        self.requests.append(json.loads((folder / "request.json").read_text())["create"])
        self.before(len(self.requests))
        values = read_settings(self.ini)
        self.module.effective = {key: values.get(key.lower(), BASE[key]) for key in BASE}
        self.module.effective |= getattr(self.module, "personal", {})
        os.environ[engine_check.FOLDER_VARIABLE] = str(folder)
        from pipeline_ue_import_validator.unreal_adapter import project_state, startup

        startup.register()
        project_state.run()

    def __call__(self, *arguments: str) -> tuple[int, str, str]:
        self.requests.clear()
        words = ["setup", "--editor", sys.executable, "--project", str(self.project)]
        code = cli.main([*words, *arguments])
        captured = self.capsys.readouterr()
        return code, captured.out, captured.err

    def lists(self) -> list[list[str]]:
        values = read_settings(self.ini)
        found = [pipeline_stacks(values[key.lower()]) for key in BASE]
        return [each for stack in found for _, lists in stack for each in lists]


@pytest.fixture
def game(
    engine: tuple[ModuleType, list[tuple[str, str]]],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path_factory: pytest.TempPathFactory,
) -> Game:
    module, _ = engine
    module.__dict__["assets"] = {DEFAULT: fake.Object("/Interchange/Pipelines/Default")}
    (project / "Game.uproject").touch()
    module.__dict__["engine_config"] = tmp_path_factory.mktemp("Engine")
    lines = "".join(f"{key}={value}\n" for key, value in BASE.items())
    (module.engine_config / "BaseEngine.ini").write_text(f"{SECTION}\n{lines}")
    game = Game(module, project, capsys)
    game.ini.write_bytes(START)
    monkeypatch.setenv(engine_check.FOLDER_VARIABLE, "")
    monkeypatch.setattr(subprocess, "run", game.start)
    return game


def test_without_write_nothing_changes(game: Game) -> None:
    code, out, err = game()
    assert (code, err, game.requests) == (0, "", [False])
    assert out.splitlines()[-3:] == [
        f"CHANGE {INI}: make the pipeline the last one of 3 lists",
        "CREATE Content/PipelineUeImportValidator/ImportValidator.uasset",
        "Nothing has been changed. Close the editor, then add --write to do this.",
    ]
    assert "OK Unreal Engine 5.5.4" in out
    assert "NOT stopped" not in out  # the setup itself repairs this
    assert game.ini.read_bytes() == START
    assert project_setup.PIPELINE not in game.module.assets
    assert not (game.project / "Saved").exists()


def test_setup_twice_and_removal(game: Game) -> None:
    code, out, err = game("--write")
    assert (code, err, game.requests) == (0, "", [True, False])
    assert "Done." in out
    ours = project_setup.PIPELINE
    assert game.lists() == [[DEFAULT, ours], [DEFAULT, "/I/T.T", ours], [DEFAULT, ours]]
    assert game.ini.read_bytes().startswith(START + b"\r\n" + SECTION.encode())
    (backup,) = (game.project / "Saved/PipelineUeImportValidator").iterdir()
    assert backup.read_bytes() == START
    assert backup.name in out

    written = game.ini.read_bytes()
    code, out, _ = game("--write")
    assert (code, out.splitlines()[-1]) == (0, "Nothing to change.")
    assert game.ini.read_bytes() == written

    code, out, _ = game("--remove")
    assert (code, out.splitlines()[0]) == (
        0,
        f"CHANGE {INI}: take the pipeline out of 3 lists",
    )
    assert game.ini.read_bytes() == written

    code, out, err = game("--remove", "--write")
    assert (code, err, game.requests) == (0, "", [False, False])
    assert game.lists() == [[DEFAULT], [DEFAULT, "/I/T.T"], [DEFAULT]]
    assert "is no longer used" in out
    assert ours in game.module.assets
    assert game("--remove", "--write")[1] == "Nothing to change.\n"


def test_a_missing_settings_file_is_created(game: Game) -> None:
    game.ini.unlink()
    code, out, _ = game("--write")
    assert code == 0
    assert "Backup" not in out
    assert len(game.lists()) == 3


def test_a_missing_file_is_missing_again_after_a_failure(game: Game) -> None:
    game.ini.unlink()
    game.module.fails = "save"
    assert game("--write")[0] == 6
    assert not game.ini.exists()
    game.module.fails = ""

    def lose(number: int) -> None:
        if number == 2:
            game.module.assets.clear()

    game.before = lose
    assert game("--write")[0] == 6
    assert not game.ini.exists()


def test_an_existing_pipeline_of_this_tool_is_used(game: Game) -> None:
    mine = "/Game/Mine.Mine"
    game.module.assets[mine] = fake.InterchangePythonPipelineAsset("ImportValidatorPipeline")
    value = stacks(Assets=[DEFAULT, mine], Textures=[mine, DEFAULT])
    game.ini.write_bytes(f"{SECTION}\nContentImportSettings={value}\n".encode())
    code, out, _ = game("--write")
    assert (code, "CREATE" in out) == (0, False)
    assert game.lists() == [[DEFAULT, mine]] * 3


def test_only_the_asset_is_missing(game: Game) -> None:
    assert game("--write")[0] == 0
    written = game.ini.read_bytes()
    del game.module.assets[project_setup.PIPELINE]
    code, out, _ = game("--write")
    assert (code, "CREATE" in out) == (0, True)
    assert game.ini.read_bytes() == written


def test_other_problems_come_first(game: Game) -> None:
    (game.project / "pipeline.toml").unlink()
    code, out, _ = game("--write")
    assert code == 6
    assert "pipeline.toml" in out
    assert out.splitlines()[-1] == "Nothing has been changed. Solve the problems above first."
    assert game.ini.read_bytes() == START
    assert project_setup.PIPELINE not in game.module.assets


@pytest.mark.parametrize(
    ("fails", "words"), [("create", "could not be created"), ("save", "could not be saved")]
)
def test_an_asset_that_cannot_be_created(game: Game, fails: str, words: str) -> None:
    game.module.fails = fails
    code, _, err = game("--write")
    assert code == 6
    assert words in err
    assert game.ini.read_bytes() == START


def test_another_asset_is_never_replaced(game: Game) -> None:
    other = fake.Object("/Game/Other")
    game.module.assets[project_setup.PIPELINE] = other
    code, _, err = game("--write")
    assert code == 6
    assert "exists, but it is not a pipeline of this tool" in err
    assert game.module.assets[project_setup.PIPELINE] is other
    assert game.ini.read_bytes() == START

    value = stacks(Scene=[DEFAULT, project_setup.PIPELINE])
    game.ini.write_bytes(f"{SECTION}\nSceneImportSettings={value}\n".encode())
    assert game("--remove", "--write")[1] == "Nothing to change.\n"


def test_a_deleted_asset_is_taken_out_of_the_lists(game: Game) -> None:
    assert game("--write")[0] == 0
    del game.module.assets[project_setup.PIPELINE]
    code, out, _ = game("--remove", "--write")
    assert (code, "no longer used" in out) == (0, False)
    assert project_setup.PIPELINE not in str(game.lists())


def test_an_asset_alone_can_fail(game: Game) -> None:
    assert game("--write")[0] == 0
    written = game.ini.read_bytes()
    del game.module.assets[project_setup.PIPELINE]

    def lose(number: int) -> None:
        if number == 2:
            game.module.assets.clear()

    game.before = lose
    code, out, _ = game("--write")
    assert (code, "is as before" in out, "was created" in out) == (6, False, True)
    assert game.ini.read_bytes() == written


def test_disabled_checks_are_mentioned(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIPELINE_UE_IMPORT_VALIDATOR_DISABLE", "1")
    assert "disabled by PIPELINE_UE_IMPORT_VALIDATOR_DISABLE" in game("--write")[2]


@pytest.mark.parametrize("present", [True, False])
def test_personal_settings_are_not_shared(game: Game, present: bool) -> None:
    if present:
        game.ini.write_bytes(f"{SECTION}\nContentImportSettings={CONTENT}\n".encode())
    # Such values can be in Saved/Config, in UserEngine.ini or in the file of one platform.
    paths = [DEFAULT, "/Game/Mine.Mine"]
    game.module.assets[paths[1]] = fake.InterchangePythonPipelineAsset("ImportValidatorPipeline")
    game.module.personal = {"ContentImportSettings": stacks(Assets=paths, Textures=paths)}
    before = game.ini.read_bytes()
    code, _, err = game("--write")
    assert code == 6
    assert "Set as Default" in err
    assert game.ini.read_bytes() == before
    assert project_setup.PIPELINE not in game.module.assets


@pytest.mark.parametrize(
    "content",
    [
        b"\xff",
        f"{SECTION}\n+SceneImportSettings={SCENE}\n".encode(),
        f"{SECTION}\nSceneImportSettings=(((\n".encode(),
    ],
)
def test_a_file_that_cannot_be_changed_safely(game: Game, content: bytes) -> None:
    def personal(_: int) -> None:
        game.module.personal = BASE

    game.before = personal
    game.ini.write_bytes(content)
    code, _, err = game("--write")
    assert code == 6
    assert err.startswith("ERROR ")
    assert game.ini.read_bytes() == content


def test_a_read_only_file(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "access", lambda *_: False)  # an administrator can always write
    assert game()[0] == 0
    code, _, err = game("--write")
    assert code == 6
    assert "read-only" in err
    assert game.ini.read_bytes() == START
    assert project_setup.PIPELINE not in game.module.assets  # it would be there for nothing


def test_nothing_to_change_needs_no_check_out(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    assert game("--write")[0] == 0
    monkeypatch.setattr(os, "access", lambda *_: False)
    code, out, _ = game("--write")
    assert (code, out.splitlines()[-1]) == (0, "Nothing to change.")


def test_a_result_that_does_not_work_is_taken_back(game: Game) -> None:
    def lose(number: int) -> None:
        if number == 2:
            game.module.personal = BASE

    game.before = lose
    code, out, _ = game("--write")
    assert code == 6
    assert "does not use the new value" in out
    assert out.splitlines()[-2:] == [
        f"The setup did not work, so {INI} is as before.",
        "Content/PipelineUeImportValidator/ImportValidator.uasset was created and stays. "
        "The next setup uses it.",
    ]
    assert game.ini.read_bytes() == START


def test_an_engine_that_fails_after_the_change(game: Game) -> None:
    def fail(number: int) -> None:
        if number == 2:
            raise OSError("no engine")

    game.before = fail
    code, out, err = game("--write")
    assert code == 6
    assert "no engine" in err
    assert out.index("Backup of") < out.index("is as before") < out.index("was created")
    assert game.ini.read_bytes() == START


def test_a_later_change_is_not_overwritten(game: Game) -> None:
    def edit(number: int) -> None:
        if number == 2:
            game.ini.write_bytes(b"[New]\n")
            game.module.personal = BASE

    game.before = edit
    code, out, err = game("--write")
    assert code == 6
    assert "was not restored" in err
    assert "is as before" not in out
    assert "was created and stays" in out
    assert game.ini.read_bytes() == b"[New]\n"


def test_the_file_comes_back_even_if_nothing_can_be_shown(
    game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(number: int) -> None:
        if number == 2:
            game.module.personal = BASE
            monkeypatch.setattr(cli, "printable", lambda *_: 1 / 0)

    game.before = fail
    with pytest.raises(ZeroDivisionError):
        game("--write")
    assert game.ini.read_bytes() == START


def test_unreadable_values_after_the_change(game: Game) -> None:
    def spoil(number: int) -> None:
        if number == 2:
            game.module.personal = {"SceneImportSettings": "x"}

    game.before = spoil
    code, out, _ = game("--write")
    assert code == 6
    assert "ERROR SceneImportSettings: expected fields" in out


def test_errors_of_the_file_system(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    (game.project / "Saved").write_text("a file")
    code, _, err = game("--write")
    assert code == 6
    assert "could not be written" in err
    game.ini.unlink()
    game.ini.mkdir()
    code, _, err = game("--write")
    assert code == 6
    assert "cannot be read" in err


@pytest.mark.parametrize("name", ["Config", "Saved"])
def test_links_out_of_the_project_are_not_followed(
    game: Game, tmp_path_factory: pytest.TempPathFactory, name: str
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    if name == "Config":
        (game.project / name).rename(outside / name)
    else:
        (outside / name).mkdir()
    try:
        (game.project / name).symlink_to(outside / name, target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot create links")
    code, _, err = game("--write")
    assert code == 6
    assert "leads out of the project" in err
    assert game.ini.read_bytes() == START
    assert list((outside / name).rglob("*-*.ini")) == []


def test_a_file_that_cannot_be_restored(game: Game) -> None:
    def replace(number: int) -> None:
        if number == 2:
            game.ini.unlink()
            game.module.personal = BASE

    game.before = replace
    code, _, err = game("--write")
    assert code == 6
    assert "could not be restored" in err


@pytest.mark.parametrize(
    "change",
    [
        {"settings": {}},
        {"settings": {**BASE, "SceneImportSettings": 1}},
        {"pipelines": [1]},
        {"asset": "yes"},
        {"defaults": None},
        {"diagnosis": []},
        {"diagnosis": [["key"]]},
        {"diagnosis": None},
    ],
)
def test_odd_answers_are_refused(change: dict[str, Any]) -> None:
    good = {
        "settings": BASE,
        "defaults": BASE,
        "pipelines": [],
        "asset": "ready",
        "diagnosis": [["a", "OK"]],
    }
    assert project_setup.read_state(good) is not None
    assert project_setup.read_state({**good, **change}) is None
    assert project_setup.read_state([]) is None


def test_japanese(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIPELINE_INIT_LANG", "ja")
    out = game()[1]
    assert "まだ何も変えていません" in out
    assert "OK 必要なプラグイン" in out


def test_usage(game: Game) -> None:
    (game.project / "Game.uproject").unlink()
    assert game()[0] == 2
