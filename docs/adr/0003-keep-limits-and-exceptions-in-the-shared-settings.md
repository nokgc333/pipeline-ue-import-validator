# 0003: Keep limits and exceptions in the shared settings

## Status

Accepted

## Context

A project already describes its names and folders in `pipeline.toml`, which `pipeline-init` creates and reads. The
import checks need the same names, and also limits and exceptions of their own.

## Considered options

- A separate settings file for this tool.
- Settings inside Unreal Engine, such as project settings or a data asset.
- A `[tool.ue-import-validator]` table in `pipeline.toml`, read with the reader of `pipeline-init`.
- `pipeline-exceptions.toml` of `pipeline-init` for the exceptions.

## Decision

Use one table in `pipeline.toml` for limits, overrides and exceptions, and the reader of `pipeline-init` for names.
Prefixes come from the `Config/pipeline-init-unreal.json` that `pipeline-init` writes. Exceptions stay in the table,
because `pipeline-exceptions.toml` accepts only the rules of `pipeline-init`. No limit has a default value.

## Consequences

- Good: one source for names, reviewed in version control and readable without the engine.
- Good: an exception needs a reason and an approver next to the limit it breaks.
- Bad: the tool depends on `pipeline-init`. Three attributes that it reads are not in the list of stable names there,
  so each is read in one function. The tests run with `pipeline-init` 1.0.1, the oldest supported version; a newer one
  has to be tested as well when it appears.
- Bad: artists cannot change limits in the editor. This is intended.

## Links

- [Settings](../../src/pipeline_ue_import_validator/settings.py),
  [overrides and exceptions](../../src/pipeline_ue_import_validator/resolution.py) and
  [prefixes](../../src/pipeline_ue_import_validator/unreal_config.py)
- [Test of the imported names](../../tests/test_package.py)
