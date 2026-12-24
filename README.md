# pipeline-ue-import-validator

English | [日本語](README.ja.md)

![CI](https://github.com/nokgc333/pipeline-ue-import-validator/actions/workflows/ci.yml/badge.svg)

Being built to check one asset at the moment it is imported into Unreal Engine, stop the import when it breaks a rule, and explain why.
This release runs the same checks from the command line only.

![Terminal output of check-facts for the violation examples: each line has the measured value, the limit and the remedy](docs/images/examples.svg)

## Status

0.1.0 is an alpha release. The checks, settings, messages and the command line work without Unreal Engine.
**0.1.0 has no part that runs inside Unreal Engine, so it does not stop any import.**
The source here contains the first piece of that part, tested only against a fake engine.

**Nothing has been verified in Unreal Engine 5.4 or later.**
The [design document](docs/design.md) lists what was only read in engine source or documentation.

## Try it without Unreal Engine

Prerequisite: [uv](https://docs.astral.sh/uv/). The package is not on PyPI yet.

```sh
git clone https://github.com/nokgc333/pipeline-ue-import-validator
cd pipeline-ue-import-validator
uv sync
uv run pipeline-ue-import-validator check-facts examples/violations.json --project examples
```

It judges the assets described in [examples/violations.json](examples/violations.json) and exits with 1.
[examples/passing.json](examples/passing.json) has assets that pass.
Messages follow the system language, English or Japanese. Set `PIPELINE_INIT_LANG` to `en` or `ja` to choose.

## Checks

| Rule | What it checks |
|------|----------------|
| UIV-N001 | The type prefix of the name, such as `SM_` |
| UIV-N002 | Characters other than `A-Z a-z 0-9 _` in the name |
| UIV-S001 | The longest edge of the bounding box, in centimeters |
| UIV-P001 | The number of triangles |
| UIV-L001 | The number of LODs |
| UIV-C001 | Simple collision |
| UIV-M001 | The number of material slots |
| UIV-T001 | The longest edge of a texture |
| UIV-T002 | Texture edges that are not a power of two (a warning by default) |
| UIV-X001 | An exception without a reason or an approver; it has no effect (a warning by default) |
| UIV-X002 | A rule that could not be decided after creation; it never counts as passed |

## Settings

Create the project with [pipeline-init](https://github.com/nokgc333/pipeline-init) and its `--dcc unreal` option.
In an existing project, set `enabled = true` under `[dcc.unreal]` and run `pipeline-init init --add-missing`.
Then add these tables to `pipeline.toml`. A limit that is not set is not checked, and names are checked only with
the `naming` table. The numbers are examples, not recommendations.

```toml
[tool.ue-import-validator]
config_version = "1.0"

[tool.ue-import-validator.naming]
new_asset = "assign"

[tool.ue-import-validator.static_mesh]
max_triangles = 50000
max_material_slots = 4

[tool.ue-import-validator.texture]
max_size = 4096
```

[examples/pipeline.toml](examples/pipeline.toml) shows more settings: exclusions, limits for one folder, and
exceptions that need a reason and an approver and can have an expiry date.

| Command | Purpose |
|---------|---------|
| `pipeline-ue-import-validator config [PATH]` | Show the settings that apply |
| `pipeline-ue-import-validator check-facts FILE [--project PATH]` | Judge the assets described in a JSON file |

Exit codes: 0 no error, 1 at least one asset is blocked, 2 usage error, 3 configuration error, 5 internal error.
Warnings, undecided rules and assets that were not checked are shown but exit with 0.

## Planned

- Stop before creation: a source file with an error creates no assets.
- Check after creation: remaining errors are reported on save and rejected on editor submission.

## Design

See [the design document](docs/design.md) for scope, architecture, and planned interfaces.

## Development

Prerequisite: [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.

```sh
uv sync
uv run pytest
uv run ruff check
uv run mypy
```

## License

[MIT](LICENSE) © 2026 Naoki Kaneko.
