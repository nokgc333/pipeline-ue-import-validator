"""Check per-asset settings resolution against independent matching and real projects."""

import random
import tomllib
from dataclasses import replace
from importlib.resources import files
from pathlib import Path

import pipeline_init
import pytest

from pipeline_ue_import_validator.core.model import (
    AssetKind,
    Finding,
    Limits,
    Outcome,
    Severity,
    Verdict,
)
from pipeline_ue_import_validator.resolution import (
    apply_severities,
    is_excluded,
    matches,
    resolve_limits,
)
from pipeline_ue_import_validator.settings import Override, Settings, SettingsError, load_settings

MESH = AssetKind.STATIC_MESH
SOURCE = "project/pipeline.toml"


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("a", "a", True),
        ("a", "x/a", False),
        ("a", "ab", False),
        ("ab", "a", False),
        ("A", "a", False),
        ("*", "abc", True),
        ("a*", "a", True),
        ("*", "a/b", False),
        ("a?", "ab", True),
        ("a?", "a", False),
        ("?", "界", True),
        ("?", "ab", False),
        ("**/a", "a", True),
        ("**/a", "x/y/a", True),
        ("a/**/b", "a/b", True),
        ("a/**/b", "a/x/y/b", True),
        ("a/**", "a", True),
        ("a/**", "a/x/y", True),
        ("**/**/a", "a", True),
        ("**/**/a", "x/a", True),
        ("**", "a/b", True),
        ("**", "", True),
        ("a/**/b", "a/bb", False),
        ("**/part", "counterpart", False),
        ("[a]{!}", "[a]{!}", True),
        ("[a]", "a", False),
        ("素材/*.資産", "素材/木.資産", True),
        ("*", "a" * 4096, True),
        ("**", "a" * 4097, False),
    ],
)
def test_matching(pattern: str, path: str, expected: bool) -> None:
    assert matches(pattern, path) is expected


def brute(pattern: str, path: str) -> bool:
    """Enumerate wildcard lengths recursively for tiny independent reference cases."""

    def segment(p: str, s: str) -> bool:
        if not p:
            return not s
        if p[0] == "*":
            return any(segment(p[1:], s[i:]) for i in range(len(s) + 1))
        return bool(s) and (p[0] == "?" or p[0] == s[0]) and segment(p[1:], s[1:])

    def walk(p: list[str], s: list[str]) -> bool:
        if not p:
            return not s
        if p[0] == "**":
            return any(walk(p[1:], s[i:]) for i in range(len(s) + 1))
        return bool(s) and segment(p[0], s[0]) and walk(p[1:], s[1:])

    return walk(pattern.split("/"), path.split("/"))


def test_seeded_matcher_and_worst_cases() -> None:
    rng = random.Random(4721)
    for _ in range(4000):
        pattern = "/".join(
            rng.choices(["a", "b", "*", "?", "a*?", "**", "[a]"], k=rng.randrange(1, 5))
        )
        path = "/".join(rng.choices(["a", "b", "ab", "界", "[a]"], k=rng.randrange(1, 5)))
        assert matches(pattern, path) == brute(pattern, path), (pattern, path)
    assert not matches("*a" * 100 + "b", "a" * 4096)
    assert not matches("**/" * 200 + "b", "/".join(["a"] * 1000))


@pytest.mark.parametrize(
    ("overrides", "kind", "expected"),
    [
        ((), MESH, Limits(max_triangles=10, require_collision=True)),
        ((), AssetKind.MATERIAL, Limits()),
        (
            (Override(path="other/**", limits={MESH: {"max_triangles": 20}}),),
            MESH,
            Limits(max_triangles=10, require_collision=True),
        ),
        (
            (Override(path="**", limits={AssetKind.TEXTURE: {"max_texture_size": 20}}),),
            MESH,
            Limits(max_triangles=10, require_collision=True),
        ),
        (
            (Override(path="**", limits={MESH: {"max_triangles": 20}}),),
            MESH,
            Limits(max_triangles=20, require_collision=True),
        ),
        (
            (
                Override(path="**", limits={MESH: {"min_lods": 3, "max_triangles": 20}}),
                Override(
                    path="Content/**",
                    limits={MESH: {"max_triangles": 30, "require_collision": False}},
                ),
            ),
            MESH,
            Limits(max_triangles=30, min_lods=3),
        ),
        (
            (
                Override(path="**", limits={MESH: {"max_triangles": 30}}),
                Override(path="**", limits={MESH: {"max_triangles": 20}}),
            ),
            MESH,
            Limits(max_triangles=20, require_collision=True),
        ),
    ],
)
def test_overrides(overrides: tuple[Override, ...], kind: AssetKind, expected: Limits) -> None:
    settings = Settings(
        source=SOURCE,
        limits={MESH: {"max_triangles": 10, "require_collision": True}},
        overrides=overrides,
    )
    assert resolve_limits(settings, kind, "Content/SM_Tree.uasset") == expected
    assert settings.limits[MESH] == {"max_triangles": 10, "require_collision": True}


@pytest.mark.parametrize(
    ("base", "changes", "index", "key"),
    [
        ({"min_size_cm": 10}, [{"max_size_cm": 5}], 0, "max_size_cm"),
        ({"max_size_cm": 5}, [{"min_size_cm": 10}], 0, "min_size_cm"),
        ({}, [{"min_size_cm": 10}, {"max_size_cm": 5}], 1, "max_size_cm"),
        ({"min_size_cm": 5}, [{"max_size_cm": 0}], 0, "max_size_cm"),
        ({}, [{"min_size_cm": 10}, {"max_size_cm": 5}, {"min_size_cm": 11}], 1, "max_size_cm"),
        ({"min_size_cm": 10}, [{"max_size_cm": 5}, {"min_size_cm": 8}], 0, "max_size_cm"),
        (
            {"min_size_cm": 10},
            [{"max_size_cm": 5}, {"max_size_cm": 20}, {"min_size_cm": 30}],
            2,
            "min_size_cm",
        ),
        ({}, [{"min_size_cm": 10}, {"max_size_cm": 5}, {"min_lods": 2}], 1, "max_size_cm"),
    ],
)
def test_merged_size_conflict(
    base: dict[str, int], changes: list[dict[str, int]], index: int, key: str
) -> None:
    settings = Settings(
        source=SOURCE,
        limits={MESH: base},
        overrides=tuple(Override(path="**", limits={MESH: change}) for change in changes),
    )
    with pytest.raises(SettingsError) as caught:
        resolve_limits(settings, MESH, "Content/a.uasset")
    assert caught.value.source == SOURCE
    assert caught.value.location == f"tool.ue-import-validator.overrides[{index}].static_mesh.{key}"
    assert "min_size_cm <= max_size_cm" in caught.value.reason


def test_size_equality_and_repaired_intermediate_conflict() -> None:
    settings = Settings(
        source=SOURCE,
        limits={MESH: {"min_size_cm": 10}},
        overrides=(
            Override(path="**", limits={MESH: {"max_size_cm": 5}}),
            Override(path="**", limits={MESH: {"max_size_cm": 10}}),
        ),
    )
    assert resolve_limits(settings, MESH, "a") == Limits(min_size_cm=10, max_size_cm=10)


@pytest.mark.parametrize(
    ("path", "by_ruleset", "expected"),
    [
        ("Content/backup/a.uasset", True, True),
        ("Content/ThirdParty/a.uasset", False, True),
        ("Content/a.uasset", False, False),
    ],
)
def test_exclusions_and_source(tmp_path: Path, path: str, by_ruleset: bool, expected: bool) -> None:
    rules = files("pipeline_init").joinpath("rulesets/game-ue.toml").read_text(encoding="utf-8")
    version = tomllib.loads(rules)["ruleset"]["version"]
    config = tmp_path / "pipeline.toml"
    config.write_text(
        '[pipeline]\nschema_version = "1.0"\n[project]\nname = "test"\nruleset = "game-ue"\n'
        f'ruleset_version = "{version}"\n'
        '[tool.ue-import-validator]\nconfig_version = "1.0"\nexclude = ["Content/ThirdParty/**"]\n',
        encoding="utf-8",
    )
    project = pipeline_init.load(tmp_path)
    settings = load_settings(project)
    assert settings is not None and settings.source == str(config)
    assert project.ruleset.is_excluded(path) is by_ruleset
    assert is_excluded(project, settings, path) is expected


@pytest.mark.parametrize(
    ("before", "after"), [(Severity.ERROR, Severity.WARNING), (Severity.WARNING, Severity.ERROR)]
)
@pytest.mark.parametrize("undetermined", [(), ("UIV-L001",)])
def test_severities(before: Severity, after: Severity, undetermined: tuple[str, ...]) -> None:
    finding = Finding(
        rule_id="UIV-C001",
        severity=before,
        path="Content/a",
        measured=0,
        limit=1,
        suggestion="Add collision",
    )
    untouched = replace(finding, rule_id="UIV-P001", severity=Severity.WARNING)
    verdict = Verdict((untouched, finding), undetermined)
    settings = Settings(source=SOURCE, severity={finding.rule_id: after})
    result = apply_severities(verdict, settings)
    assert result == Verdict((replace(finding, severity=after), untouched), undetermined)
    assert result.undetermined == verdict.undetermined
    assert result.findings[1] == untouched
    assert verdict.findings[0] == finding and verdict.findings[0].severity == before
    assert result is not verdict
    assert result.outcome == (
        Outcome.BLOCK
        if after == Severity.ERROR
        else Outcome.UNDETERMINED
        if undetermined
        else Outcome.PASS
    )
    assert apply_severities(Verdict(), settings) == Verdict()
