# 0002: Never count an unknown value as passed

## Status

Accepted

## Context

Some measurements are missing: before creation because the engine has not made them yet, and afterwards because a
function failed or a file is broken. A tool that treats them as good hides exactly the assets that need attention.

## Considered options

- Treat an unknown value as passed.
- Treat an unknown value as a violation of its rule.
- Give it a result of its own.

## Decision

Use a third result, `undetermined`. Before creation, the import continues and the rule is judged again afterwards. If
the value is still unknown then, the rule UIV-X002 reports it, by default as an error; `on_unknown` can make it a
warning. A rule is still decided when every possible value gives the same result: a source polygon count above the
limit is a violation, and a mesh with enough LODs passes whether or not it uses Nanite.

## Consequences

- Good: a result of `pass` means that every rule with a limit was decided. A kind of asset without a prefix in the
  shared settings has no naming rule.
- Bad: Data Validation has no third result. With `on_unknown = "warning"`, it accepts such an asset with a warning.
- Good: the message names the missing measurement instead of a violation that may not exist.
- Bad: a change in the engine that breaks a measurement stops work until someone fixes it or sets `on_unknown`.

## Links

- [Result type](../../src/pipeline_ue_import_validator/core/model.py) and
  [evaluation](../../src/pipeline_ue_import_validator/evaluation.py)
- [Tests](../../tests/test_evaluation.py) and [Nanite tests](../../tests/core/test_nanite.py)
