# pipeline-ue-import-validator

English | [日本語](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/README.ja.md)

![CI](https://github.com/nokgc333/pipeline-ue-import-validator/actions/workflows/ci.yml/badge.svg)

Checks one asset at the moment it is imported into Unreal Engine, stops the import when it breaks a rule, and explains why.
**The Unreal Engine part has been tried in one version only, UE 5.5.4 on a Mac. [The results](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/docs/ue-check.md) list what is still open.**

![Terminal output of check-facts for the violation examples: each line has the measured value, the limit and the remedy](https://raw.githubusercontent.com/nokgc333/pipeline-ue-import-validator/main/docs/images/examples.svg)

## Status

0.5.0 is a beta release. The checks, settings, messages and the command line work without Unreal Engine.
The part that runs inside the editor stops imports in UE 5.5.4. With Git, a hook must stop submissions, as described in
*Before a commit* below. Perforce, UE 5.4, later versions and Windows have not been tried.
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
Messages are in English or Japanese. The command follows the system, and the editor part follows the editor. Set `PIPELINE_INIT_LANG` to `en` or `ja` to choose.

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

It works only with the plugin, and only after you make its pipeline the last one in every Interchange pipeline stack.

- **Before creation:** a source file creates no assets if an error can already be proven, such as too many triangles
  or an invalid character in a name. Other files continue. Assets imported before this tool was added are reimported
  without this step.
- **After creation:** the size, LODs and collision of a mesh, and the size of a texture that comes with an FBX or glTF
  file, are known only now, so these errors do not stop the import.
  They are reported, and nothing is deleted. Data Validation repeats the checks on save, and reports remaining errors.
  With Git, the editor does not run it before a commit, so such an asset can still be submitted without
  the hook below. The engine's command `-run=DataValidation` does not load this check either and reports success.
- **Names:** with `new_asset = "assign"`, a new asset gets its correct name: `tree_model_v003.fbx` becomes `SM_tree`.
  If another asset has that name, the import stops, unless it may be a reimport. Existing assets are never renamed.
- **Self-diagnosis:** `diagnose()` lists what is missing in the project for the checks to work.

Results go to the Output Log and to `Saved/PipelineReports/ue-import-validator/`.
The editor itself shows a notification when an import fails, but without the reason, because no
suitable function for Python was found in UE 5.5.4. The reason is in the Output Log. Errors found on save are also in
the message log.

### Installation

The plugin needs UE 5.4 or later. The command `setup` was tried in UE 5.5.4 on a Mac, and so were the steps by hand:
the asset, one of the lists and *Set as Default* in a Japanese editor.

Use release 0.5.0 or later. Earlier ones have no `setup`, and in UE 5.5 the self-diagnosis of 0.3.0 reports a problem
that no setting can solve.

1. Download `PipelineUeImportValidator-X.Y.Z.zip` from the [latest release](https://github.com/nokgc333/pipeline-ue-import-validator/releases/latest).
   It contains everything the plugin needs.
2. Unpack it into the `Plugins` folder of the Unreal project.
3. Install the command in the version of the plugin with `uv tool install pipeline-ue-import-validator==X.Y.Z`. Add the
   settings below to `pipeline.toml`, close the editor, and run:

   ```sh
   pipeline-ue-import-validator setup --project PATH --editor PATH/TO/UnrealEditor-Cmd
   ```

   It only shows what it would do, although the engine itself may add other settings to `Config/DefaultEngine.ini`, as at
   every start. With `--write`, it creates the pipeline asset, makes it the last pipeline of every
   list in `Config/DefaultEngine.ini`, and runs the self-diagnosis. If that fails, it puts the old settings file back.
   Then submit both files.

`setup` can run again at any time, for example after somebody has added a list. `setup --remove --write` takes the
pipeline out of every list, but it deletes no asset. The project gets its own copy of the engine's lists, so later
changes of the engine to these lists have no effect. The same is true after the steps by hand.

#### By hand

These steps replace the command in step 3. The settings in `pipeline.toml` are still needed.

1. Start the editor. In the Content Browser, create an *Interchange Python Pipeline* asset from the Interchange group,
   choose `ImportValidatorPipeline` as its class, and save it.
2. In the project settings, under *Engine > Interchange*, add that asset as the last pipeline of every list. Every stack
   under *Import Content* and *Import Into Level* has the list `Pipelines`, and one more for each entry of
   `Per Translator Pipelines`. UE 5.5.4 has 11 lists in total.
3. Click *Set as Default* on the same page. Otherwise the change is saved only for you, and the self-diagnosis does not
   see it.
4. If the engine does not use Interchange for FBX files, add `Interchange.FeatureFlags.Import.FBX=1` under
   `[SystemSettings]` in `Config/DefaultEngine.ini`. It is on in UE 5.5.4 and off in UE 5.1.
5. Restart the editor and run this in its Python console. Every line must start with `OK`; the others say what to do.

```python
from pipeline_ue_import_validator.unreal_adapter.diagnosis import diagnose

diagnose()
```

To turn the checks off, start the editor with the environment variable `PIPELINE_UE_IMPORT_VALIDATOR_DISABLE=1`.
To remove the plugin, first remove the asset from every stack, for example with `setup --remove --write`. In the source of UE 5.1, an import can crash the editor
if a stack still names a pipeline that no longer loads.

### Before a commit

This command starts the engine without a window, checks the asset files that are staged, and fails if one has an error:

```sh
pipeline-ue-import-validator check-assets --staged --project PATH --editor PATH/TO/UnrealEditor-Cmd
```

It needs the plugin in the project and the command from `uv tool install pipeline-ue-import-validator`, both in release
0.4.0 or later. To run it before each commit, copy
[examples/pre-commit](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/examples/pre-commit) to `.git/hooks/` and set its paths. For CI, name the files instead of `--staged`.

- An asset that cannot be checked also stops the commit, for example when the engine does not start.
- In UE 5.5.4 on a Mac, it took 11 seconds from a terminal. The hook also stopped *Submit Content* in the editor, but
  that took 70 seconds, and the editor did not show why. The reason is in the newest file below
  `Saved/PipelineReports/ue-import-validator/`.
- Git skips every hook with `--no-verify`, so check again in CI if that matters.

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
| `pipeline-ue-import-validator setup --editor PATH [--project PATH] [--write] [--remove] [--timeout SECONDS]` | Connect the checks with an Unreal project |
| `pipeline-ue-import-validator check-assets (--staged \| FILE...) --editor PATH [--project PATH] [--timeout SECONDS]` | Check saved assets with Unreal Engine |
| `pipeline-ue-import-validator check-facts FILE [--project PATH]` | Judge the assets described in a JSON file |

Exit codes: 0 no error, 1 at least one asset is blocked, 2 usage error, 3 configuration error, 5 internal error, 6
`check-assets` could not check an asset or `setup` did not work. Warnings, undecided rules and assets that were not checked are shown but exit with 0.

From 1.0.0 on, settings, results, commands and exit codes stay compatible for all 1.x releases. The
[design](https://github.com/nokgc333/pipeline-ue-import-validator/blob/main/docs/design.md#interface-stability-1x) lists what is covered. Releases in 0.x may still change them.

## Planned

- Checks with UE 5.4, Windows, Perforce and production assets.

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
