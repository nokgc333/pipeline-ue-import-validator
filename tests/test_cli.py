"""Run the two commands as a user would, and check exit codes, output and input errors."""

import errno
import io
import json
import os
import runpy
import subprocess
import sys
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path

import pytest

from pipeline_ue_import_validator import cli

TOML = """
[pipeline]
schema_version = "1.0"
[project]
name = "sample"
ruleset = "game-ue"
ruleset_version = "0.4.0"
"""
TOOL = """
[tool.ue-import-validator]
config_version = "1.0"
on_unknown = "warning"
exclude = ["Content/ThirdParty/**"]
[tool.ue-import-validator.severity]
"UIV-M001" = "warning"
[tool.ue-import-validator.naming]
[tool.ue-import-validator.static_mesh]
max_triangles = 50000
max_material_slots = 2
[tool.ue-import-validator.texture]
max_size = 4096
[[tool.ue-import-validator.overrides]]
path = "Content/Hero/**"
[tool.ue-import-validator.overrides.static_mesh]
max_triangles = 90000
"""
UNREAL = {
    "format": "pipeline-init-unreal",
    "version": "1.0",
    "content_root": "Content",
    "asset_prefixes": {"static_mesh": "SM_", "texture": "T_"},
}
MESH: dict[str, object] = {
    "kind": "static_mesh",
    "stage": "post_creation",
    "name": "SM_tree",
    "path": "Content/Props/SM_tree.uasset",
    "triangles": 50000,
    "material_slots": 2,
}
Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    monkeypatch.setenv("PIPELINE_INIT_LANG", "en")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pipeline.toml").write_text(TOML + TOOL, encoding="utf-8")
    (tmp_path / "Config").mkdir()
    (tmp_path / "Config" / "pipeline-init-unreal.json").write_text(json.dumps(UNREAL))

    def call(*arguments: str) -> tuple[int, str, str]:
        code = cli.main(list(arguments))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return call


def facts(*assets: object, **changes: object) -> str:
    data = {"format": "ue-import-facts", "version": "1.0", "assets": list(assets), **changes}
    Path("facts.json").write_text(json.dumps(data), encoding="utf-8")
    return "facts.json"


def test_passing_assets(run: Run) -> None:
    excluded = {**MESH, "name": "x", "path": "Content/ThirdParty/x.uasset"}
    assert run("check-facts", facts(MESH, excluded)) == (
        0,
        "NOT CHECKED x: excluded\nAssets: 2 (0 blocked, 0 undetermined, 1 passed, 1 not checked)\n",
        "",
    )


def test_violations_are_explained_in_the_chosen_language(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = facts({**MESH, "triangles": 82000, "material_slots": 3})
    code, out, err = run("check-facts", file)
    assert (code, err) == (1, "")
    first, second, summary = out.splitlines()
    assert first.startswith("WARNING UIV-M001 SM_tree: The number of material slots is 3 (")
    assert second.startswith("ERROR UIV-P001 SM_tree: It has 82,000 triangles (maximum 50,000). ")
    assert summary == "Assets: 1 (1 blocked, 0 undetermined, 0 passed, 0 not checked)"

    monkeypatch.setenv("PIPELINE_INIT_LANG", "ja")
    code, out, _ = run("check-facts", file)
    assert code == 1
    assert "三角形が82,000あります" in out
    assert out.endswith("アセット: 1件 (停止 1, 判定不能 0, 合格 0, 検査なし 0)\n")


def test_unknown_values_are_shown_and_never_counted_as_passed(run: Run) -> None:
    unknown = {key: value for key, value in MESH.items() if key != "triangles"}
    code, out, _ = run("check-facts", facts({**unknown, "stage": "pre_creation"}))
    assert code == 0
    assert out == (
        "UNDETERMINED UIV-P001 SM_tree: decided after creation\n"
        "Assets: 1 (0 blocked, 1 undetermined, 0 passed, 0 not checked)\n"
    )
    code, out, _ = run("check-facts", facts(unknown))
    assert code == 0
    assert out.startswith("WARNING UIV-X002 SM_tree: UIV-P001 could not be checked")
    assert out.endswith("Assets: 1 (0 blocked, 1 undetermined, 0 passed, 0 not checked)\n")


def test_project_option_and_file_are_independent(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / facts(MESH)
    elsewhere = tmp_path.parent / f"{tmp_path.name}-elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert run("check-facts", str(file))[0] == 3
    assert run("check-facts", str(file), "--project", str(tmp_path))[0] == 0


def test_all_fields_are_read(run: Run) -> None:
    from pipeline_ue_import_validator.facts import load_facts

    full = {
        **MESH,
        "source": "tree.fbx",
        "size_cm": [1, 2.5, 3],
        "polygons": 4,
        "lods": 1,
        "simple_collisions": 0,
        "complex_as_simple": False,
        "size_px": [64, 32],
    }
    (read,) = load_facts(Path(facts(full)))
    assert (read.source, read.size_cm, read.polygons, read.lods) == ("tree.fbx", (1, 2.5, 3), 4, 1)
    assert (read.simple_collisions, read.complex_as_simple, read.size_px) == (0, False, (64, 32))
    (empty,) = load_facts(Path(facts({**MESH, "triangles": None, "size_cm": None})))
    assert (empty.triangles, empty.size_cm, empty.lods) == (None, None, None)


@pytest.mark.parametrize(
    ("change", "location"),
    [
        ({"kind": "mesh"}, "assets[1].kind"),
        ({"kind": None}, "assets[1].kind"),
        ({"stage": ["post_creation"]}, "assets[1].stage"),
        ({"name": ""}, "assets[1].name"),
        ({"name": 1}, "assets[1].name"),
        ({"path": "/Game/SM_tree"}, "assets[1].path"),
        ({"path": None}, "assets[1].path"),
        ({"source": 1}, "assets[1].source"),
        ({"triangles": 1.5}, "assets[1].triangles"),
        ({"triangles": True}, "assets[1].triangles"),
        ({"triangles": 2**63}, "assets[1].triangles"),
        ({"size_cm": [1, 2]}, "assets[1].size_cm"),
        ({"size_cm": [1, 2, "3"]}, "assets[1].size_cm"),
        ({"size_cm": [1, 2, 10**400]}, "assets[1].size_cm"),
        ({"size_px": [1.0, 2]}, "assets[1].size_px"),
        ({"complex_as_simple": 0}, "assets[1].complex_as_simple"),
        ({"triangle": 1}, "assets[1].triangle"),
    ],
)
def test_wrong_facts_are_a_usage_error(run: Run, change: dict[str, object], location: str) -> None:
    code, out, err = run("check-facts", facts(MESH, {**MESH, **change}))
    assert (code, out) == (2, "")
    assert f"facts.json: {location}: expected" in err or f"{location}: unknown key" in err


@pytest.mark.parametrize(
    "changes",
    [{"format": "x"}, {"version": "2.0"}, {"assets": {}}, {"assets": []}, {"asset": []}],
)
def test_wrong_documents_are_a_usage_error(run: Run, changes: dict[str, object]) -> None:
    assert run("check-facts", facts(MESH, **changes))[0] == 2


def test_missing_required_key_missing_file_and_bad_json(run: Run, tmp_path: Path) -> None:
    code, _, err = run("check-facts", facts({"kind": "texture"}))
    assert code == 2 and "assets[0].stage" in err
    code, _, err = run("check-facts", "none.json")
    assert code == 2 and "not found" in err and "add-missing" not in err
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert run("check-facts", "bad.json")[0] == 2


def test_config_shows_what_applies(run: Run, tmp_path: Path) -> None:
    code, out, err = run("config")
    assert (code, err) == (0, "")
    assert out.splitlines() == [
        f"file: {tmp_path.resolve() / 'pipeline.toml'}",
        "content_root: Content",
        "on_unknown: warning",
        "naming.new_asset: assign",
        "prefix.static_mesh: SM_",
        "prefix.texture: T_",
        "ruleset.exclude[0]: **/backup/**",
        "ruleset.exclude[1]: *.blend1",
        "exclude[0]: Content/ThirdParty/**",
        "severity.UIV-M001: warning",
        "static_mesh.max_triangles: 50000",
        "static_mesh.max_material_slots: 2",
        "texture.max_size: 4096",
        "overrides[0].path: Content/Hero/**",
        "overrides[0].static_mesh.max_triangles: 90000",
    ]
    assert run("config", str(tmp_path / "Config"))[:2] == (0, out)


def test_configuration_errors_and_warnings(run: Run, tmp_path: Path) -> None:
    toml = tmp_path / "pipeline.toml"
    toml.write_text(TOML + TOOL.replace("max_size", "max_sise"), encoding="utf-8")
    for arguments in (("config",), ("check-facts", facts(MESH))):
        code, out, err = run(*arguments)
        assert (code, out) == (3, "")
        assert "tool.ue-import-validator.texture.max_sise: unknown key" in err

    toml.write_text(TOML + TOOL.replace('"1.0"', '"1.3"'), encoding="utf-8")
    code, _, err = run("config")
    assert code == 0 and err.startswith("WARNING ") and "newer minor 1.3" in err

    toml.write_text(TOML, encoding="utf-8")
    for arguments in (("config",), ("check-facts", facts({**MESH, "triangles": 10**9}))):
        code, out, err = run(*arguments)
        assert (code, out) == (0, "")
        assert "nothing is checked" in err


def test_usage_help_and_version(run: Run, capsys: pytest.CaptureFixture[str]) -> None:
    for arguments, code in (([], 2), (["unknown"], 2), (["--help"], 0), (["--version"], 0)):
        with pytest.raises(SystemExit) as caught:
            cli.main(arguments)
        assert caught.value.code == code


def test_internal_errors_fail_closed(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "evaluate", broken)
    code, out, err = run("check-facts", facts(MESH))
    assert (code, out) == (5, "")
    assert "internal error" in err and "boom" in err


@pytest.mark.parametrize(("encoding", "japanese"), [("cp1252", False), ("cp932", True)])
def test_output_fits_the_stream(
    run: Run, monkeypatch: pytest.MonkeyPatch, encoding: str, japanese: bool
) -> None:
    file = facts({**MESH, "name": "SM_木é", "triangles": 82000})
    monkeypatch.setenv("PIPELINE_INIT_LANG", "ja")
    buffer = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(buffer, encoding=encoding))
    assert cli.main(["check-facts", file]) == 1
    sys.stdout.flush()
    assert ("三角形" in buffer.getvalue().decode(encoding)) is japanese


def test_module_and_installed_command(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    (entry,) = entry_points(group="console_scripts", name="pipeline-ue-import-validator")
    assert entry.load() is cli.main
    monkeypatch.setattr(sys, "argv", ["x", "check-facts", facts({**MESH, "triangles": 50001})])
    with pytest.raises(SystemExit) as caught:
        runpy.run_module("pipeline_ue_import_validator", run_name="__main__")
    assert caught.value.code == 1
    command = [sys.executable, "-m", "pipeline_ue_import_validator", "check-facts", facts(MESH)]
    done = subprocess.run(command, capture_output=True, timeout=60)
    assert (done.returncode, done.stderr) == (0, b"")


def test_assets_without_any_rule_are_not_called_passed(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = '[tool.ue-import-validator]\nconfig_version = "1.0"\n'
    material = {**MESH, "kind": "material"}
    useless = "[tool.ue-import-validator.static_mesh]\nlod_required_above_triangles = 5\n"
    for tool, asset in ((table, MESH), (table + useless, MESH), (TOOL, material)):
        (tmp_path / "pipeline.toml").write_text(TOML + tool, encoding="utf-8")
        code, out, _ = run("check-facts", facts(asset))
        assert code == 0
        assert out == (
            "NOT CHECKED SM_tree: no rule is set for this kind and path\n"
            "Assets: 1 (0 blocked, 0 undetermined, 0 passed, 1 not checked)\n"
        )
    monkeypatch.setenv("PIPELINE_INIT_LANG", "ja")
    assert (
        "NOT CHECKED SM_tree: 当てはまる規則の設定がありません\n"
        in run("check-facts", facts(material))[1]
    )


def test_mistyped_project_never_falls_back_to_a_parent(run: Run) -> None:
    for arguments in (
        ("config", "typo"),
        ("config", "pipeline.toml"),
        ("check-facts", facts(MESH), "--project", "Config/typo"),
    ):
        code, out, err = run(*arguments)
        assert (code, out) == (2, "")
        assert "not an existing folder" in err


def test_config_warns_about_size_limits_that_conflict(run: Run, tmp_path: Path) -> None:
    tool = (
        TOOL
        + "min_size_cm = 10\n"
        + TOOL[TOOL.index("[[") :].replace("max_triangles = 90000", "max_size_cm = 9")
    )
    tool = tool.replace("max_triangles = 50000", "max_size_cm = 5")
    (tmp_path / "pipeline.toml").write_text(TOML + tool, encoding="utf-8")
    code, _, err = run("config")
    assert code == 0
    assert "overrides[0].static_mesh: min_size_cm is above max_size_cm" in err
    assert "overrides[1]" not in err


@pytest.mark.parametrize("closed", ["stdout", "stderr"])
@pytest.mark.parametrize(
    ("command", "expected"),
    [("config", 0), ("check-facts good", 0), ("check-facts bad", 1), ("check-facts none", 2)],
)
def test_missing_or_broken_streams_keep_the_exit_code(
    run: Run, tmp_path: Path, closed: str, command: str, expected: int
) -> None:
    Path(facts(MESH)).rename("good")
    Path(facts({**MESH, "triangles": 82000})).rename("bad")
    start = f"import sys; sys.{closed} = None; from pipeline_ue_import_validator.cli import main; "
    program = [sys.executable, "-c", start + "sys.exit(main())", *command.split()]
    assert subprocess.run(program, capture_output=True, timeout=60).returncode == expected
    reader, writer = os.pipe()
    os.close(reader)
    try:
        streams = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, closed: writer}
        module = [sys.executable, "-m", "pipeline_ue_import_validator", *command.split()]
        done = subprocess.run(module, timeout=60, **streams)  # type: ignore[call-overload]
    finally:
        os.close(writer)
    assert done.returncode == expected
    assert b"internal error" not in (done.stderr or b"")


def test_broken_pipe_is_silenced_but_other_write_errors_are_not(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken(io.TextIOWrapper):
        error: OSError = OSError(errno.EINVAL, "broken pipe on Windows")

        def write(self, text: str, /) -> int:
            raise self.error

    file = facts(MESH)
    with open(tmp_path / "out", "wb") as raw:
        stream = Broken(raw, encoding="utf-8")
        monkeypatch.setattr(sys, "stdout", stream)
        assert cli.main(["check-facts", file]) == 0
        stream.error = OSError(errno.ENOSPC, "no space left")
        assert cli.main(["check-facts", file]) == 5
        stream.detach()
    monkeypatch.setattr(sys, "stdout", None)
    assert cli.main(["check-facts", file]) == 0


def test_config_shows_whether_each_exception_works(run: Run, tmp_path: Path) -> None:
    entry = '[[tool.ue-import-validator.exceptions]]\npath = "Content/a"\nrule = "UIV-P001"\n'
    complete = entry + 'reason = "r"\napprover = "a"\n'
    tool = TOOL + complete + complete + "expires = 2000-01-01\n" + entry
    (tmp_path / "pipeline.toml").write_text(TOML + tool, encoding="utf-8")
    code, out, _ = run("config")
    assert code == 0
    assert out.splitlines()[-3:] == [
        "exceptions[0]: UIV-P001 Content/a (no end date)",
        "exceptions[1]: UIV-P001 Content/a (until 2000-01-01, expired)",
        "exceptions[2]: UIV-P001 Content/a (no effect: reason, approver missing)",
    ]
