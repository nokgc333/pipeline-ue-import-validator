import pytest

from pipeline_ue_import_validator.unreal_ini import pipeline_stacks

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
