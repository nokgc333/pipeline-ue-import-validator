# pipeline-ue-import-validator

English | [日本語](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/README.ja.md)

![CI](https://github.com/nokgc333/pipeline-ue-import-validator/actions/workflows/ci.yml/badge.svg)

Checks one asset at the moment it is imported into Unreal Engine, stops the import when it breaks a rule, and explains why.
**The Unreal Engine part has only been tested against a fake engine. Nothing has been verified in Unreal Engine 5.4 or later.**

![Terminal output of check-facts for the violation examples: each line has the measured value, the limit and the remedy](https://raw.githubusercontent.com/nokgc333/pipeline-ue-import-validator/main/docs/images/examples.svg)

## Status

0.3.0 is a beta release. The checks, settings, messages and the command line work without Unreal Engine.
The part that runs inside the editor is written, but it has never run in a real one, and its installation steps are
a draft. Do not rely on it to stop imports.
The [design document](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/docs/design.md) lists what was only read in engine source or documentation.

## Try it without Unreal Engine

Prerequisite: [uv](https://docs.astral.sh/uv/). The examples are only in the repository:

```sh
git clone https://github.com/nokgc333/pipeline-ue-import-validator
cd pipeline-ue-import-validator
uv sync
uv run pipeline-ue-import-validator check-facts examples/violations.json --project examples
```

It judges the assets described in [examples/violations.json](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/examples/violations.json) and exits with 1.
[examples/passing.json](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/examples/passing.json) has assets that pass.
Messages follow the system language, English or Japanese. Set `PIPELINE_INIT_LANG` to `en` or `ja` to choose.

To use the command in your own project, install it with `uv tool install pipeline-ue-import-validator`.
The settings below also need the `pipeline-init` command: `uv tool install pipeline-init`.

## Checks

| Rule | What it checks |
|------|----------------|
| UIV-N001 | The type prefix of the name, such as `SM_` |
| UIV-N002 | Characters other than `A-Z a-z 0-9 _` in the name |
| UIV-S001 | The longest edge of the bounding box, in centimeters |
| UIV-P001 | The number of triangles |
| UIV-L001 | The number of LODs, except for Nanite meshes |
| UIV-C001 | Simple collision |
| UIV-M001 | The number of material slots |
| UIV-T001 | The longest edge of a texture |
| UIV-T002 | Texture edges that are not a power of two (a warning by default) |
| UIV-X001 | An exception without a reason or an approver; it has no effect (a warning by default) |
| UIV-X002 | A rule that could not be decided after creation; it never counts as passed |

## In Unreal Engine

This is what the editor part is written to do. None of it is verified in a real engine yet.
It works only with the plugin, and only after you make its pipeline the last one in every Interchange pipeline stack.

- **Before creation:** a source file creates no assets if an error can already be proven, such as too many triangles
  or an invalid character in a name. Other files continue. Assets imported before this tool was added are reimported
  without this step.
- **After creation:** the size, LODs and collision of a mesh are known only now, so these errors do not stop the import.
  They are reported, and nothing is deleted. Data Validation repeats the checks on save, and fails for remaining errors.
- **Names:** with `new_asset = "assign"`, a new asset gets its correct name: `tree_model_v003.fbx` becomes `SM_tree`.
  If another asset has that name, the import stops, unless it may be a reimport. Existing assets are never renamed.
- **Self-diagnosis:** `diagnose()` lists what is missing in the project for the checks to work.

Results go to the Output Log and to `Saved/PipelineReports/ue-import-validator/`.
Editor notifications and the message log are not supported yet.

### Installation (draft)

The plugin needs UE 5.4 or later. These steps come from the documentation of UE 5.5 and the source of UE 5.1. **Nobody has tried them in a real editor.**

1. Download `PipelineUeImportValidator-X.Y.Z.zip` from the [latest release](https://github.com/nokgc333/pipeline-ue-import-validator/releases/latest).
   It contains everything the plugin needs.
2. Unpack it into the `Plugins` folder of the Unreal project and start the editor.
3. Create an *Interchange Python Pipeline* asset, and choose `ImportValidatorPipeline` as its Python class.
4. In the project settings, under Interchange, add that asset as the last pipeline of every stack, for content and for
   levels.
5. If the engine does not use Interchange for FBX files, add `Interchange.FeatureFlags.Import.FBX=1` under
   `[SystemSettings]` in `Config/DefaultEngine.ini`. It is off in UE 5.1.
6. Restart the editor and run this in its Python console. Every line must start with `OK`; the others say what to do.

```python
from pipeline_ue_import_validator.unreal_adapter.diagnosis import diagnose

diagnose()
```

To turn the checks off, start the editor with the environment variable `PIPELINE_UE_IMPORT_VALIDATOR_DISABLE=1`.
To remove the plugin, first remove the asset from every stack. In the source of UE 5.1, an import can crash the editor
if a stack still names a pipeline that no longer loads.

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

[examples/pipeline.toml](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/examples/pipeline.toml) shows more settings: exclusions, limits for one folder, and
exceptions that need a reason and an approver and can have an expiry date. Set `nanite_max_triangles` to give Nanite
meshes their own limit.

| Command | Purpose |
|---------|---------|
| `pipeline-ue-import-validator config [PATH]` | Show the settings that apply |
| `pipeline-ue-import-validator check-facts FILE [--project PATH]` | Judge the assets described in a JSON file |

Exit codes: 0 no error, 1 at least one asset is blocked, 2 usage error, 3 configuration error, 5 internal error.
Warnings, undecided rules and assets that were not checked are shown but exit with 0.

## Planned

- A check of everything above in a real engine.
- Editor notifications and the message log.

## Design

See [the design document](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/docs/design.md) for scope, architecture, interfaces and known limits,
and [the decision records](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/docs/adr/README.md) for the reasons.

## Security

See the [security policy](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/SECURITY.md). This tool prevents mistakes, not attacks.

## Development

Prerequisite: [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.

```sh
uv sync
uv run pytest
uv run ruff check
uv run mypy
```

## License

[MIT](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/LICENSE) © 2026 Naoki Kaneko.
