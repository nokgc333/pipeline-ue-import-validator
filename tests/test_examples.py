"""Judge the bundled examples: no violation is missed and nothing else is reported (NFR-004)."""

import random
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pipeline_ue_import_validator import cli
from pipeline_ue_import_validator.core import AssetFacts, AssetKind, Limits, Stage, Verdict
from pipeline_ue_import_validator.core.geometry import check_size, check_triangles
from pipeline_ue_import_validator.core.mesh import check_collision, check_lods, check_material_slots
from pipeline_ue_import_validator.core.texture import check_power_of_two, check_texture_size
from pipeline_ue_import_validator.evaluation import evaluate, is_checked, load_configuration
from pipeline_ue_import_validator.facts import load_facts

ROOT = Path(__file__).parents[1]
EXAMPLES = ROOT / "examples"
EXPECTED = {
    "tree": "UIV-N001",
    "SM_rock-a": "UIV-N002",
    "SM_coin": "UIV-S001",
    "SM_house": "UIV-P001",
    "SM_bridge": "UIV-L001",
    "SM_crate": "UIV-C001",
    "SM_lamp": "UIV-M001",
    "SM_barrel": "UIV-X002",
    "T_sky": "UIV-T001",
    "T_icon": "UIV-T002",
}


def test_each_example_gets_exactly_the_expected_rules() -> None:
    configuration = load_configuration(EXAMPLES)
    assert configuration is not None
    passing = load_facts(EXAMPLES / "passing.json")
    assert {facts.kind for facts in passing} == set(AssetKind)
    for facts in passing:
        assert is_checked(facts, configuration)
        assert evaluate(facts, configuration) == Verdict(), facts.name
    without = replace(configuration, settings=replace(configuration.settings, exceptions=()))
    needed = [facts.name for facts in passing if evaluate(facts, without).findings]
    assert needed == ["SM_statue"]
    found = {
        facts.name: {finding.rule_id for finding in evaluate(facts, configuration).findings}
        for facts in load_facts(EXAMPLES / "violations.json")
    }
    # An unknown triangle count leaves the triangle limit and the LOD rule undecided.
    assert found == {name: {rule_id} for name, rule_id in EXPECTED.items()}


@pytest.mark.parametrize(("name", "code"), [("passing", 0), ("violations", 1)])
def test_documented_commands(name: str, code: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)
    assert cli.main(["check-facts", f"examples/{name}.json", "--project", "examples"]) == code


def test_image_matches_the_real_output() -> None:
    script = [sys.executable, str(ROOT / "scripts" / "make_demo_svg.py"), "--check"]
    done = subprocess.run(script, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr


CHECKS: tuple[Callable[[AssetFacts, Limits], Verdict], ...] = (
    check_size,
    check_triangles,
    check_lods,
    check_collision,
    check_material_slots,
    check_texture_size,
    check_power_of_two,
)
LOOSER: dict[str, Callable[[int], Any]] = {
    "min_size_cm": lambda value: value - 1 if value else None,
    "max_size_cm": lambda value: value + 1,
    "max_triangles": lambda value: value + 1,
    "nanite_max_triangles": lambda value: value + 1,
    "min_lods": lambda value: value - 1 if value else None,
    "lod_required_above_triangles": lambda value: value + 1,
    "require_collision": lambda value: False,
    "allow_complex_as_simple": lambda value: True,
    "max_material_slots": lambda value: value + 1,
    "max_texture_size": lambda value: value + 1,
    "require_power_of_two": lambda value: False,
}


def test_loosening_a_limit_never_adds_a_violation() -> None:
    rng = random.Random(35)
    removed: Counter[str] = Counter()
    for _ in range(20_000):
        largest = rng.choice([1, 2, 6])
        size = (rng.randint(1, largest), rng.randint(1, largest), rng.randint(1, largest))
        facts = AssetFacts(
            kind=rng.choice(list(AssetKind)),
            stage=rng.choice(list(Stage)),
            name="x",
            path="Content/x.uasset",
            size_cm=rng.choice([None, size]),
            triangles=rng.choice([None, rng.randint(0, 6)]),
            polygons=rng.choice([None, rng.randint(0, 6)]),
            lods=rng.choice([None, rng.randint(1, 4)]),
            nanite=rng.choice([None, False, False, False, True]),
            simple_collisions=rng.choice([None, 0, 1]),
            complex_as_simple=rng.choice([None, False, True]),
            material_slots=rng.choice([None, rng.randint(0, 6)]),
            size_px=rng.choice([None, size[:2]]),
        )
        limits = Limits(
            min_size_cm=rng.randint(0, 3),
            max_size_cm=rng.randint(3, 6),
            max_triangles=rng.randint(0, 6),
            nanite_max_triangles=rng.randint(0, 6),
            min_lods=rng.randint(0, 4),
            lod_required_above_triangles=rng.randint(0, 6),
            require_collision=rng.random() < 0.7,
            allow_complex_as_simple=rng.random() < 0.3,
            max_material_slots=rng.randint(0, 6),
            max_texture_size=rng.randint(1, 6),
            require_power_of_two=rng.random() < 0.7,
        )
        name = rng.choice(list(LOOSER))
        looser = replace(limits, **{name: LOOSER[name](getattr(limits, name))})
        for check in CHECKS:
            before = {finding.rule_id for finding in check(facts, limits).findings}
            after = {finding.rule_id for finding in check(facts, looser).findings}
            assert after <= before, (name, facts, limits)
            removed[name] += len(before - after)
    # Every limit must have made a real difference, or the loop above proves nothing about it.
    assert set(removed) == set(LOOSER)
    assert min(removed.values()) >= 10, removed


@pytest.mark.parametrize("readme", ["README.md", "README.ja.md"])
def test_settings_in_the_readme_apply_every_listed_rule(readme: str, tmp_path: Path) -> None:
    text = (ROOT / readme).read_text(encoding="utf-8")
    example = (EXAMPLES / "pipeline.toml").read_text(encoding="utf-8")
    generated = example[: example.index("# Every number")]
    settings = text.split("```toml\n")[1].split("```")[0]
    (tmp_path / "pipeline.toml").write_text(generated + settings, encoding="utf-8")
    shutil.copytree(EXAMPLES / "Config", tmp_path / "Config")
    configuration = load_configuration(tmp_path)
    assert configuration is not None
    found = {
        facts.name
        for facts in load_facts(EXAMPLES / "violations.json")
        if evaluate(facts, configuration).findings
    }
    assert found == {"tree", "SM_rock-a", "SM_house", "SM_lamp", "SM_barrel", "T_sky"}
