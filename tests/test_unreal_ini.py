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


def test_a_stack_without_pipelines_is_kept() -> None:
    assert pipeline_stacks('(pipelinestacks=(("A", ()),("B", (Other=1))))') == [
        ("A", []),
        ("B", []),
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
