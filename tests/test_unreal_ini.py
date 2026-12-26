import pytest

from pipeline_ue_import_validator.unreal_ini import (
    SECTION,
    change_pipelines,
    pipeline_stacks,
    settings_in,
    with_settings,
)

ENGINE_DEFAULT = (  # ContentImportSettings in BaseEngine.ini of UE 5.1, shortened
    '(DefaultPipelineStackOverride=((Materials, "Materials"),(Textures, "Textures")),'
    "ShowPipelineStacksConfigurationDialogOverride=((Textures, False)),"
    'PipelineStacks=(("Assets", (Pipelines=("/I/A.A","/I/B.B"))),("Tex (old), 2", (Pipelines=()))),'
    'DefaultPipelineStack="Assets",bShowPipelineStacksConfigurationDialog=True)'
)


def test_engine_format() -> None:
    assert pipeline_stacks(ENGINE_DEFAULT) == [
        ("Assets", [["/I/A.A", "/I/B.B"]]),
        ("Tex (old), 2", [[]]),
    ]


@pytest.mark.parametrize("order", ["{own},{base}", "{base},{own}"])
def test_lists_for_single_translators_are_included(order: str) -> None:
    fields = order.format(own='PerTranslator=((T="x",Pipelines=("/I/T.T")))', base="Pipelines=(A)")
    ((name, lists),) = pipeline_stacks(f"(PipelineStacks=((Assets, ({fields}))))")
    assert name == "Assets" and sorted(lists) == [["/I/T.T"], ["A"]]


def test_missing_lists_count_as_empty() -> None:
    for fields, expected in (
        ('PerTranslator=((T="x",Pipelines=(A)))', [[], ["A"]]),
        ('PerTranslator=((T="x"),(T="y",Pipelines=(B))),Pipelines=(A)', [["A"], [], ["B"]]),
        ("PerTranslator=(),Pipelines=(A)", [["A"]]),
    ):
        assert pipeline_stacks(f"(PipelineStacks=((S, ({fields}))))") == [("S", expected)]


def test_a_stack_without_pipelines_is_kept() -> None:
    assert pipeline_stacks('(pipelinestacks=(("A", ()),("B", (Other=(x)))))') == [
        ("A", [[]]),
        ("B", [[]]),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "text",
        "()",
        "(A=1)",
        "(PipelineStacks=())",
        "(PipelineStacks=x)",
        "(PipelineStacks=((A, ())),PipelineStacks=((B, ())))",
        "(PipelineStacks=(A))",
        "(PipelineStacks=((A)))",
        "(PipelineStacks=((A, B)))",
        "(PipelineStacks=(((), ())))",
        "(PipelineStacks=((A, (Pipelines=x))))",
        "(PipelineStacks=((A, (Pipelines=((B))))))",
        "(PipelineStacks=((A, ()))",
        "(PipelineStacks=((A, ()))) more",
        "(PipelineStacks=((A ())))",
        "(,)",
        '(PipelineStacks=(("A, ())))',
    ],
)
def test_anything_else_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        pipeline_stacks(text)


OURS = "/Game/V.V"
TWO = (
    '(Other=((Pipelines=("/I/X.X"))),PipelineStacks=(("A, (1)", ( Pipelines = ("/I/A.A","/I/B.B"),'
    'PerTranslatorPipelines=((Translator="t",Pipelines=("/I/C.C")))))),Last="A")'
)


def test_the_pipeline_becomes_the_last_of_every_list() -> None:
    text, lists = change_pipelines(TWO, {OURS}, OURS)
    assert lists == 2
    assert text == TWO.replace('"/I/B.B"', f'"/I/B.B","{OURS}"').replace(
        '"/I/C.C"', f'"/I/C.C","{OURS}"'
    )
    assert change_pipelines(text, {OURS}, OURS) == (text, 0)
    assert change_pipelines(text, {OURS}, None) == (TWO, 2)
    assert change_pipelines(TWO, {OURS}, None) == (TWO, 0)


@pytest.mark.parametrize(
    ("before", "last", "after"),
    [
        ("()", OURS, f'("{OURS}")'),
        (f'("{OURS}",A)', OURS, f'(A,"{OURS}")'),
        (f"(A,{OURS})", OURS, f"(A,{OURS})"),
        ('(A,"/Game/Mine.Mine")', OURS, '(A,"/Game/Mine.Mine")'),
        (f'("{OURS}", A ,"/Game/Mine.Mine")', None, "(A)"),
        (f'("{OURS}")', None, "()"),
    ],
)
def test_pipelines_of_this_tool_are_used_once(before: str, last: str | None, after: str) -> None:
    text = "(PipelineStacks=((S, (Pipelines={}))))"
    known = {OURS, "/Game/Mine.Mine"}
    assert change_pipelines(text.format(before), known, last)[0] == text.format(after)


@pytest.mark.parametrize(
    "text", ["(PipelineStacks=((S, ())))", "()", "(PipelineStacks=((S, (Pipelines=(A)))"]
)
def test_a_change_that_would_not_work_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        change_pipelines(text, {OURS}, OURS)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_only_the_value_changes(encoding: str, end: str) -> None:
    lines = [
        "; 日本語",
        "[Other]",
        "A=0",
        SECTION.upper() + " ; x",
        " a = (1=2)",
        "+B=1",
        "",
        "[Last]",
        "A=3",
    ]
    data = end.join(lines).encode(encoding)
    lines[4] = " a =new"
    assert with_settings(data, {"A": "new"}) == end.join(lines).encode(encoding)
    lines.insert(4, "C=c")
    assert with_settings(data, {"A": "new", "C": "c"}) == end.join(lines).encode(encoding)
    assert with_settings(data, {}) == data


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("", f"{SECTION}\nA=1\nB=2\n"),
        ("[X]", f"[X]\n\n{SECTION}\nA=1\nB=2\n"),
        ("[X]\r\n", f"[X]\r\n\r\n{SECTION}\r\nA=1\r\nB=2\r\n"),
        (SECTION, f"{SECTION}\nA=1\nB=2\n"),
    ],
)
def test_a_missing_section_or_value_is_added(before: str, after: str) -> None:
    data = with_settings(before.encode(), {"A": "1", "B": "2"})
    assert data == after.encode()
    assert settings_in(data) == {"a": "1", "b": "2"}


@pytest.mark.parametrize("lines", ["+A=1", "A=1\nA=2", "!A=ClearArray\nA=1"])
def test_values_with_a_history_are_not_replaced(lines: str) -> None:
    with pytest.raises(ValueError, match="more than once or with an operator"):
        with_settings(f"{SECTION}\n{lines}".encode(), {"A": "3"})
