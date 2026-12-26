# 0001: Stop imports with a Python pipeline

## Status

Accepted. It stops imports in [UE 5.5.4](../ue-check.md); other versions are not verified.

## Context

A violation is cheapest to fix before the asset exists and other assets use it.
Unreal Engine calls its Data Validation only for assets that already exist, and on save only after the save.

## Considered options

- An Interchange pipeline in Python that disables the nodes from which assets are created.
- A C++ plugin with the same hook.
- Only Data Validation, which rejects the asset when it is submitted.
- Deleting the asset after the import.

## Decision

Use an Interchange pipeline in Python, placed last in every stack, and disable the factory nodes of a file with an
error. Repeat the checks after the import and in Data Validation, for facts that are unknown before creation and for
files that do not pass through Interchange.

## Consequences

- Good: no build for each engine version, and the logic can be tested without the engine.
- Good: a rejected file leaves no asset behind, and nothing ever has to be deleted.
- Bad: a technical artist has to add the pipeline to every stack, by hand or with `setup --write`. The self-diagnosis
  reports a missing one.
- Bad: sizes, LODs and collisions are known only after creation, so they cannot stop an import.
- Bad: a reimport uses the pipelines stored in the asset, so older assets bypass this step.

## Links

- [Pipeline](../../src/pipeline_ue_import_validator/unreal_adapter/pipeline.py) and
  [its tests](../../tests/test_import_gate.py)
- [Self-diagnosis](../../src/pipeline_ue_import_validator/unreal_adapter/diagnosis.py)
