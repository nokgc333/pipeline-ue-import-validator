# 0004: Stop a whole source file

## Status

Accepted. Verified in [UE 5.5.4](../ue-check.md) only.

## Context

One source file often creates several assets: a mesh, its materials and its textures. Only one of them may have an
error.

## Considered options

- Stop only the asset with the error.
- Stop every asset of the source file.
- Stop the whole import, with all its files.

## Decision

Stop every asset of a source file with at least one error, and let the other files of the same import continue. List
all errors that are known before creation at once.

## Consequences

- Good: no materials without a mesh, and no mesh whose material is missing.
- Good: the artist fixes one file and imports it again. Correct files are not held back.
- Bad: correct assets of the same file have to wait.

## Links

- [Pipeline](../../src/pipeline_ue_import_validator/unreal_adapter/pipeline.py) and
  [nodes](../../src/pipeline_ue_import_validator/unreal_adapter/nodes.py)
- `test_violation_disables_every_asset_of_that_file_only` in [the tests](../../tests/test_import_gate.py)
