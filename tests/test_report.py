"""Check the shared report shape and that only this tool's own files are ever touched."""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from io import FileIO, TextIOWrapper
from pathlib import Path

import pytest

from pipeline_ue_import_validator import __version__, report
from pipeline_ue_import_validator.core import (
    AssetFacts,
    AssetKind,
    Finding,
    Severity,
    Stage,
    Verdict,
)
from pipeline_ue_import_validator.report import build_report, write_report

NOW = datetime(2026, 12, 24, 14, 5, 9, 999_999, tzinfo=timezone(timedelta(hours=9)))
STAMP = "20261224T050509Z"
FACTS = AssetFacts(
    kind=AssetKind.STATIC_MESH,
    stage=Stage.POST_CREATION,
    name="tree",
    path="Content/Props/tree.uasset",
    source="D:/work/tree_model_v003.fbx",
    triangles=82_000,
)
NAME = Finding(
    rule_id="UIV-N001",
    severity=Severity.WARNING,
    path=FACTS.path,
    measured="tree",
    limit="SM_",
    suggestion="SM_tree",
)
TRIANGLES = Finding(
    rule_id="UIV-P001", severity=Severity.ERROR, path=FACTS.path, measured=82_000, limit=50_000
)


def test_report_matches_the_shared_format(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIPELINE_INIT_LANG", "ja")
    data = build_report([(FACTS, Verdict((TRIANGLES, NAME)))], project="sample", now=NOW)
    assert data == {
        "format": "pipeline-report",
        "version": "1.0",
        "tool": "pipeline-ue-import-validator",
        "tool_version": __version__,
        "project": "sample",
        "created_at": "2026-12-24T05:05:09Z",
        "summary": {"error": 1, "warning": 1, "baselined": 0},
        "findings": [
            {
                "rule_id": "UIV-N001",
                "severity": "warning",
                "path": "Content/Props/tree.uasset",
                "message": 'The name is "tree", but it must be "SM_" followed by more characters. '
                "Source: D:/work/tree_model_v003.fbx",
                "suggestion": 'Rename it to "SM_tree".',
                "baselined": False,
            },
            {
                "rule_id": "UIV-P001",
                "severity": "error",
                "path": "Content/Props/tree.uasset",
                "message": "It has 82,000 triangles (maximum 50,000). "
                "Source: D:/work/tree_model_v003.fbx",
                "suggestion": "Reduce the source mesh, or ask your technical artist to review "
                "the limit.",
                "baselined": False,
            },
        ],
    }


def test_findings_of_several_assets_are_sorted_by_rule_then_path() -> None:
    first = replace(FACTS, path="Content/a.uasset", source=None)
    second = replace(FACTS, path="Content/b.uasset", source=None)
    results = [
        (facts, Verdict((replace(TRIANGLES, path=facts.path), replace(NAME, path=facts.path))))
        for facts in (second, first)
    ]
    data = build_report(results, project="sample", now=NOW)
    assert data == build_report(reversed(results), project="sample", now=NOW)
    findings = data["findings"]
    assert isinstance(findings, list)
    assert [(item["rule_id"], item["path"]) for item in findings] == [
        ("UIV-N001", "Content/a.uasset"),
        ("UIV-N001", "Content/b.uasset"),
        ("UIV-P001", "Content/a.uasset"),
        ("UIV-P001", "Content/b.uasset"),
    ]
    assert "Source" not in findings[0]["message"]


def folder_of(root: Path) -> Path:
    return root / "Saved" / "PipelineReports" / "ue-import-validator"


def test_file_is_readable_json_and_never_overwritten(tmp_path: Path) -> None:
    odd = replace(FACTS, name="\ud800", path="Content/木\ud800.uasset", source="\ud800\n.fbx")
    finding = replace(NAME, path=odd.path, measured=odd.name, suggestion=None)
    data = build_report([(odd, Verdict((finding,)))], project="見本", now=NOW)
    paths = [write_report(tmp_path, data, NOW) for _ in range(3)]
    assert paths == [folder_of(tmp_path) / f"{STAMP}-{number:04}.json" for number in (1, 2, 3)]
    for path in paths:
        content = path.read_bytes()
        assert content.isascii() and content.endswith(b"}\n")
        assert json.loads(content) == data


def test_only_the_oldest_own_reports_beyond_the_limit_are_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(report, "KEPT_REPORTS", 3)
    folder = folder_of(tmp_path)
    folder.mkdir(parents=True)
    others = ["notes.json", "20200101T000000Z.json", "20200101T000000Z-0001.json.bak"]
    for name in others:
        (folder / name).write_text("keep", encoding="utf-8")
    (folder / "20200101T000000Z-0009.json").mkdir()
    for year in (2023, 2021, 2022, 2024):
        (folder / f"{year}0101T000000Z-0001.json").write_text("old", encoding="utf-8")
    newest = write_report(tmp_path, {}, NOW)
    assert {path.name for path in folder.iterdir()} == {
        *others,
        "20200101T000000Z-0009.json",
        "20230101T000000Z-0001.json",
        "20240101T000000Z-0001.json",
        newest.name,
    }


def test_new_report_survives_a_clock_that_moved_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(report, "KEPT_REPORTS", 2)
    later = [write_report(tmp_path, {}, NOW + timedelta(days=day)) for day in (1, 2)]
    written = write_report(tmp_path, {}, NOW)
    assert set(folder_of(tmp_path).iterdir()) == {written, later[1]}


def test_default_limit_is_one_hundred(tmp_path: Path) -> None:
    for second in range(103):
        write_report(tmp_path, {}, NOW + timedelta(seconds=second))
    assert len(list(folder_of(tmp_path).iterdir())) == 100


def test_a_locked_old_report_does_not_lose_the_new_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(report, "KEPT_REPORTS", 1)
    write_report(tmp_path, {}, NOW)

    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", locked)
    assert write_report(tmp_path, {}, NOW + timedelta(days=1)).exists()

    def unreadable(*_: object) -> None:
        raise PermissionError("cannot list")

    monkeypatch.setattr(report, "_own_reports", unreadable)
    assert write_report(tmp_path, {}, NOW + timedelta(days=2)).exists()


@pytest.mark.parametrize("error", [OSError("no space left"), KeyboardInterrupt()])
def test_failed_write_leaves_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    with pytest.raises(TypeError):
        write_report(tmp_path, {"bad": object()}, NOW)
    assert not list(tmp_path.rglob("*.json"))

    class Full(TextIOWrapper):
        def write(self, text: str, /) -> int:
            super().write(text[:1])
            self.flush()
            raise error

    def open_full(self: Path, mode: str, **_: object) -> TextIOWrapper:
        return Full(FileIO(self, mode))

    monkeypatch.setattr(Path, "open", open_full)
    with pytest.raises(type(error)):
        write_report(tmp_path, {}, NOW)
    assert not list(tmp_path.rglob("*.json"))


def test_too_many_reports_in_one_second_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(report, "_MAX_NUMBER", 2)
    first, second = (write_report(tmp_path, {}, NOW) for _ in range(2))
    with pytest.raises(FileExistsError, match="too many"):
        write_report(tmp_path, {}, NOW)
    assert first.exists() and second.exists()


@pytest.mark.skipif(os.name == "nt", reason="creating links needs extra rights on Windows")
@pytest.mark.parametrize("linked", ["Saved", "Saved/PipelineReports/ue-import-validator"])
def test_links_out_of_the_project_are_refused(tmp_path: Path, linked: str) -> None:
    outside, root = tmp_path / "outside", tmp_path / "project"
    outside.mkdir()
    (root / linked).parent.mkdir(parents=True)
    (root / linked).symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError, match="link"):
        write_report(root, {}, NOW)
    assert not list(outside.iterdir())


@pytest.mark.skipif(os.name == "nt", reason="creating links needs extra rights on Windows")
def test_links_inside_the_project_and_loops_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(report, "KEPT_REPORTS", 1)
    content = tmp_path / "Content"
    content.mkdir()
    (content / "20200101T000000Z-0001.json").write_text("asset", encoding="utf-8")
    folder = folder_of(tmp_path)
    folder.parent.mkdir(parents=True)
    folder.symlink_to(content, target_is_directory=True)
    with pytest.raises(OSError, match="link"):
        write_report(tmp_path, {}, NOW)
    assert [path.name for path in content.iterdir()] == ["20200101T000000Z-0001.json"]
    folder.unlink()
    folder.symlink_to(folder)
    with pytest.raises(OSError):
        write_report(tmp_path, {}, NOW)


def test_missing_project_is_not_created(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        write_report(tmp_path / "typo", {}, NOW)
    assert not list(tmp_path.iterdir())


def test_numbers_of_removed_reports_are_not_reused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(report, "KEPT_REPORTS", 3)
    names = [write_report(tmp_path, {}, NOW).name for _ in range(6)]
    assert names == [f"{STAMP}-{number:04}.json" for number in range(1, 7)]
    assert sorted(path.name for path in folder_of(tmp_path).iterdir()) == names[3:]


def test_naive_times_are_rejected(tmp_path: Path) -> None:
    naive = datetime(2026, 12, 24)
    for call in (
        lambda: build_report([], project="sample", now=naive),
        lambda: write_report(tmp_path, {}, naive),
    ):
        with pytest.raises(ValueError, match="time zone"):
            call()
    assert build_report([], project="sample", now=datetime.now(UTC))["findings"] == []


def test_number_taken_by_another_process_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = write_report(tmp_path, {"writer": 1}, NOW)
    monkeypatch.setattr(report, "_last_number", lambda folder, stamp: 0)
    second = write_report(tmp_path, {"writer": 2}, NOW)
    assert second.name == f"{STAMP}-0002.json"
    assert json.loads(first.read_bytes()) == {"writer": 1}
