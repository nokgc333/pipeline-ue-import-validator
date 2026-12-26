# Design

## Purpose and scope

`pipeline-ue-import-validator` checks assets at import and editor submission.
It must explain violations with the measured value, limit, and remedy.
Pre-creation errors must prevent creation; post-creation errors must reject submission.
This document describes required behavior; the notes under IF-004 say what is implemented.

Scope includes static meshes, skeletal meshes, textures, and naming of accompanying materials.
The deliverables are a Python package, CLI, and content-only Unreal Editor plugin.

### Non-goals

- Project-wide audits, aggregate resource limits, broken references, or unused assets.
- Content repair, mesh reduction, LOD generation, or texture resizing.
- Renaming, moving, deleting, or automatically overwriting existing assets.
- External scene inspection, visual quality assessment, or a custom UI.
- Animation, audio, Blueprint, level imports, runtime imports, or C++ plugins.
- Servers, databases, and network communication.

## Verification status

Only UE 5.5.4 on a Mac has been tried; [ue-check.md](ue-check.md) has the results. The target is UE 5.4+ in the editor; compatibility must name only verified versions.
The list below came from UE 5.1 source and documentation, before that trial.

- UE 5.1 source exposes Python pre-creation hooks and skips disabled factory nodes.
- Documentation labeled 5.8 describes hooks and mesh facts; names differ from 5.1.
- UE 5.1 source runs on-save validation **after the save**. It does not block saves.
  The tool therefore reports on save and is meant to reject editor submission instead of blocking saves.
- UE 5.1 source invokes pre-submit validation. UE 5.5.4 did not for a commit with Git, so nothing rejected it;
  the command `check-assets` in a Git hook does. Perforce remains unverified.
- Documentation labeled 5.9 lists Python 3.11.8. UE 5.5.4 has the same version.

The requirements record a successful configuration example read and `doctor` check
with `pipeline-init` 1.0.1. This does not establish Unreal integration compatibility.

## Context

Technical artists manage limits and approved exceptions in project configuration.
Artists see the editor's own notification of a failed import, and the reason in the Output Log.
Rules share the existing `pipeline-init` configuration rather than a separate rule file.
Python 3.11+ is required; the only runtime dependency is `pipeline-init>=1.0.1,<2`.
Core and CLI targets are Windows 11, macOS 14+, and Ubuntu 22.04+. Python Editor Script Plugin, Interchange, and Data Validation must be enabled.

## Architecture

A single package separates core, configuration, reporting, CLI, and UE adapter layers.

```mermaid
flowchart TD
  UE[Unreal Editor] --> ADP[UE adapter]
  CLI[CLI] --> CFG[Configuration]
  CLI --> CORE[Core]
  CLI --> REP[Reporting]
  ADP --> CFG
  ADP --> CORE
  ADP --> REP
  CFG --> READER[pipeline-init public reader]
  READER --> TOML[pipeline.toml]
  CFG --> JSON[Config/pipeline-init-unreal.json]
  REP --> OUT[Report JSON]
```

Layer rules must be enforced by tests. Only the UE adapter may import `unreal`; engine-version differences belong in one file.
The core must use only the standard library and know no UE objects, files, or `pipeline_init`.
`AssetFacts` carries type, paths, stage, and measurements; unavailable values are `None`.
`Limits` contains resolved limits; `Finding` carries rule, severity, path, and message data.
`Verdict` contains findings and `pass`, `block`, or `undetermined`.
The adapter must remain thin and hold no state across imports.
Python callbacks are assumed to run on the game thread. Nothing in UE 5.5.4 contradicted this, but it was not measured.

## Import flow

```mermaid
sequenceDiagram
  participant U as Artist
  participant I as Interchange
  participant A as UE adapter
  participant C as Core
  U->>I: Import source files
  I->>A: Pre-creation stage, last pipeline
  A->>A: Reload config, assign new names, collect facts
  A->>C: Facts and resolved limits
  C-->>A: Verdict
  alt Error
    A->>I: Disable every factory node for this source
    A-->>U: Reason and remedy
  else Pass or undetermined
    I->>I: Create assets
    I->>A: Post-import notification
    A->>C: Remeasured facts and limits
    C-->>A: Verdict
    A-->>U: Report errors; retain assets
  end
```

Pre-creation checks use available factory-node or source-header facts.
Post-creation checks measure the created asset and resolve deferred checks. Data Validation must repeat the same checks using current measurements.

## Rules

Severity is configurable per rule: `error` blocks; `warning` only reports.
The table lists defaults. Decisions require enabled rules and available facts. Equality with a limit passes; findings must sort by rule ID, then path.

| ID | Default | Condition | Pre-creation decision | Post-creation decision |
| --- | --- | --- | --- | --- |
| UIV-N001 | error | Missing type prefix or empty remainder | Check proposed name | Check actual name |
| UIV-N002 | error | Characters outside ASCII letters, digits, `_` | Check proposed name | Check actual name |
| UIV-S001 | error | Longest bounding-box edge outside cm limits | Decide only with known units and bounds | Measure and compare |
| UIV-P001 | error | LOD0 triangles exceed limit | Polygon count above limit proves violation; otherwise undetermined | Count triangles and compare |
| UIV-L001 | error | Too few LODs, including LOD0 | May be undetermined | Count LODs; apply triangle trigger if configured |
| UIV-C001 | error | Required collision missing | May be undetermined | Static meshes only; inspect collision policy |
| UIV-T001 | error | Longest texture edge exceeds pixel limit | Read PNG/TGA header; defer other formats | Measure and compare |
| UIV-T002 | warning | Either texture edge is not a power of two | Read PNG/TGA header; defer other formats | Check both edges when enabled |
| UIV-M001 | error | Too many material slots | Decide if slots are available | Count slots, including repeated materials |
| UIV-X001 | warning | Exception lacks reason or approver | Reject exception and report | Reject exception and report |
| UIV-X002 | error | Measurements remain unavailable | Defer | Apply `on_unknown` |

Collision requires at least one simple shape when `require_collision = true`. `allow_complex_as_simple` controls complex-as-simple collision; its default is false.
FR-015 (Should): Nanite-enabled meshes always skip the LOD check, with or without a Nanite-specific limit.
They use `nanite_max_triangles` when provided, otherwise the ordinary `max_triangles`.
If the Nanite state is unknown, the LOD check is undetermined, unless the mesh passes it either way.
With both limits, an unknown state decides the triangle check only if both limits give the same result.
A facts file for `check-facts` therefore needs `nanite` for a mesh with fewer LODs than `min_lods`.

## Key behaviors

- **FR-008 / RULE-001:** run last in the pipeline stack. One error must disable all
  factory nodes from that source file, including accompanying assets. Other files continue.
  A rejected reimport must leave the existing asset unchanged.
- **FR-009 / RULE-002:** post-import checks must neither delete nor change assets.
  They also cover routes outside Interchange. Data Validation must remeasure, not cache verdicts.
  It reports on save and returns failure when the editor validates a submission, which it does not do with Git. External submissions are outside this gate.
- **FR-014:** with a naming table, `new_asset = "assign"` is the default; `"check"` only checks.
  Before naming checks: retain a name already starting with the correct prefix;
  otherwise, use the prefix plus ruleset-parsed `asset` if exactly one asset of that type exists;
  otherwise, prefix the proposed asset name, including multi-asset sources of the same type.
  Show the original and assigned names. Never assign on reimport or rename existing assets.
  Existing-name or within-import collisions must stop creation without assignment.
  Invalid characters must remain UIV-N002 errors, not be repaired. Other errors still block creation.
  Non-Interchange routes cannot assign names; post-checks must suggest a correction.
- **Undetermined / RULE-003:** never treat missing facts as pass. Defer pre-creation unknowns.
  If still unknown afterward, apply `on_unknown`, default `error`, alternatively `warning`.
  Verdict composition is error first, then undetermined, otherwise pass.
  After creation, each undecided rule adds one UIV-X002 that names the rule. The rule also stays
  undecided, so a warning never turns the result into a pass.
- **Opt-in / RULE-004:** absent limits mean no check. Naming requires its own table.
  Without the tool table, perform no checks or name assignment; self-diagnosis must disclose this.
- **Fail-closed / RULE-005:** configuration and internal errors must stop import and explain why.
  Internal details go to the UE log; validation failures must not crash the editor.
- **Disable switch / SEC-007:** start UE with `PIPELINE_UE_IMPORT_VALIDATOR_DISABLE=1`
  to disable checks and emit a startup warning. If needed, remove the pipeline and disable the plugin.
  Confirm normal importing with one file.
- **FR-013:** self-diagnosis must list UE/Python versions, required plugins, pipeline registration,
  validation registration, and config loading. Missing registration must say entry blocking is inactive.

## Interfaces

### IF-001: Shared configuration

Use `pipeline_init.load(start)`, its `root` and `config.name`, public `parse()` and
`NameMismatchError`, `ruleset.is_excluded()`, and public configuration error types.
`config.tools["ue-import-validator"]` exposes the tool table, but `config.tools` is not
listed in pipeline-init's frozen 1.x reader attributes. Isolate access in one function
and test the minimum and latest supported PyPI versions (TC-018). Listing the attribute
in a future upstream release remains a candidate, not an existing guarantee.
Read `asset_prefixes` and `content_root` from `Config/pipeline-init-unreal.json` version `"1.0"`.
`[dcc.unreal].content_root` takes precedence. Reject wrong JSON format or major version;
warn on a newer minor. Missing JSON is a configuration error; advise enabling Unreal
and running `pipeline-init init --add-missing`.
Ignore other keys and asset kinds: pipeline-init owns this format and may extend it.
Reject duplicate keys, prefixes outside 1-64 ASCII letters, digits, or `_`, and files over 1 MiB.
`dcc("unreal").settings` and `ruleset.exclude` are also absent from the frozen list; isolate each in one function (TC-018).

### IF-002: Tool configuration

All TOML numbers below are examples, not recommendations. Projects must choose their limits.

```toml
[tool.ue-import-validator]
config_version = "1.0"
on_unknown = "error"
exclude = ["Content/ThirdParty/**"]
[tool.ue-import-validator.severity]
"UIV-C001" = "warning"
[tool.ue-import-validator.naming]
new_asset = "assign"
[tool.ue-import-validator.static_mesh]
max_triangles = 50000
nanite_max_triangles = 2000000
min_size_cm = 1.0
max_size_cm = 5000.0
min_lods = 3
lod_required_above_triangles = 5000
require_collision = true
max_material_slots = 4
[tool.ue-import-validator.skeletal_mesh]
max_triangles = 80000
max_material_slots = 6
[tool.ue-import-validator.texture]
max_size = 4096
power_of_two = true
[[tool.ue-import-validator.overrides]]
path = "Content/Characters/**"
[tool.ue-import-validator.overrides.skeletal_mesh]
max_triangles = 120000
[[tool.ue-import-validator.exceptions]]
path = "Content/Props/SM_Hero.uasset"
rule = "UIV-P001"
reason = "Hero prop for the opening scene"
approver = "TA lead"
expires = 2027-03-31
```

Reload configuration per import. Apply type defaults, then overrides in order; later values win. Paths are project-relative with `/`; `*` stays within a level, `**` spans levels. `?` matches one character. Patterns start at the project root, cover the whole path, and are case-sensitive.
Overrides merge key by key. A minimum above the maximum that appears only after merging is reported at the override that caused it. Either ruleset exclusion or tool exclusion skips checks. Exceptions match both path and rule.
An exception lasts through its `expires` date in local time; without a date it has no end. It can name the rules N001-T002 and M001,
not UIV-X001 or UIV-X002: it allows a known violation, not a missing measurement. An expired exception simply stops working.
UIV-X001 is reported for every checked asset that matches the path of an incomplete exception, even if no limit is broken.
A reason or approver without any letter or digit counts as missing.
Missing reason/approver or an expired exception must not suppress a finding (RULE-006).
Keep UIV exceptions here: `pipeline-exceptions.toml` accepts only PI IDs.
Reject unknown keys, wrong types, negative numbers, and inverted ranges with file/key locations.
Require `config_version`. Reject incompatible config major versions; warn on newer minors.
Unknown keys remain errors even with a newer minor. UIV-X002 severity comes from `on_unknown`.

### IF-003: Results and CLI

Use `pipeline-report` version `"1.0"` unchanged; add no fields. Set `tool` to `pipeline-ue-import-validator` and `baselined` to `false`.
Convert `/Game/Props/SM_Tree` to `Content/Props/SM_Tree.uasset`. Put source location, measurements, and limits in `message` and `suggestion`.
JSON messages are always English; editor language follows `PIPELINE_INIT_LANG` (English/Japanese).
The reason of a stopped import goes to the Output Log and the report, not to a notification or the message log:
no suitable function for Python was found in UE 5.5.4, which shows its own notification of a failed import.
Messages must state target, violation, measurement, limit, and remedy, with `ERROR`/`WARNING` text.
Escape unprintable characters in names, and show at most 100 characters of each; never cut a suggested name.
Shorten sizes without making a violation look equal to its limit. Say "at least" when only polygons are known.
Without `PIPELINE_INIT_LANG`, the editor part uses the language of the editor, because the launcher starts it without
`LANG` on a Mac. The command line chooses as pipeline-init does: `LC_ALL`, `LC_MESSAGES`, `LANG`, then the Windows display language.
Write only under `Saved/PipelineReports/ue-import-validator/`; retain the newest 100 reports.
Use UTC timestamps and sequence numbers to avoid overwriting simultaneous reports.
Name files `YYYYMMDDTHHMMSSZ-NNNN.json`. Remove only regular files with such names, never the new one.
Refuse a report folder that is reached through a link below the project root. Before creation, undecided rules are not in the report,
because the shared format has no field for them.
FR-012 commands: `pipeline-ue-import-validator config [PATH]`, `check-facts FILE`, `check-assets` and `setup`.
Exit codes: 0 pass, 1 violation, 2 usage error, 3 configuration error, 5 internal error, 6 an asset could not be checked
or the setup did not work.
The codes are those of pipeline-init, where 4 is a conflict.

`check-facts` reads `{"format": "ue-import-facts", "version": "1.0", "assets": [...]}`. Each asset has the
`AssetFacts` fields; `kind`, `stage`, `name` and `path` are required, and an omitted or null measurement is unknown.
An invalid facts file is a usage error. Judge every asset before printing, so an error never follows a result.
Show an excluded asset, or one without any rule, as `NOT CHECKED`, never as passed. A project path that is not an
existing folder is a usage error, because the search for `pipeline.toml` would silently use a parent.
Undecided rules before creation are shown as `UNDETERMINED` and exit with 0. Without a tool table, warn that nothing
is checked and exit with 0. Print English when the terminal cannot show Japanese.

`check-assets (--staged | FILE...) --editor PATH` rejects errors found after creation where the editor does not, above all
before a commit with Git. It starts the engine without a window and lets the plugin judge the saved files:

- the request and the answer are JSON files in a new temporary folder, whose path is in an environment variable. The
  exit code of the engine is ignored, because other plugins can change it;
- the answer must have one valid result for each requested file, in order. Everything else exits with 6: no answer, a
  time limit, an engine that does not start, or an asset that does not load. The last errors of the engine log are shown;
- a staged file that differs from the saved file exits with 6, because the engine would judge another version;
- the settings are read from the saved `pipeline.toml`, even if it is not staged;
- excluded files, changed submodules, and files outside `Content`, are shown as `NOT CHECKED` and do not start the engine. Neither do
  the files of single actors (`__ExternalActors__`), which belong to levels;
- the engine splits its command line itself on Windows. The script is therefore named without a path, and quotes stand
  after the equals sign. Windows has not been tried.

`setup --editor PATH [--write] [--remove]` (FR-016) connects the pipeline with a project. It is the only part that changes
project settings, and only with `--write`:

- the engine starts once to say which settings the editor uses, because it offers them to Python only as text, and which
  of the listed assets are pipelines of this tool. With `--write` it also creates the missing asset, but only if
  everything else is in order. After the change it starts again, and its answer decides whether the change stays;
- the text of `Config/DefaultEngine.ini` is changed in place. Only the entries of the lists `Pipelines` change; the new
  value is read again and compared with what was wanted. A key with an operator, a second value or an unknown format is
  refused. The engine never writes this file for the tool;
- values that only one person or one computer uses are never made the settings of the project. If the file has no value,
  the one of the engine's `BaseEngine.ini` is taken. If the editor uses other lists than that, nothing is changed.
  A file for another platform, such as `Config/Windows/WindowsEngine.ini`, is not noticed;
- a pipeline asset that somebody made by hand is used instead of a new one, since two would check everything twice;
- the old file is kept in `Saved/PipelineUeImportValidator`. It comes back if the engine fails or reports a problem,
  unless the file has changed again or the command itself is killed; the path of the old file is therefore shown before
  the second start. A created asset stays, because the tool deletes no asset;
- an open editor cannot be detected. It keeps the old settings, and *Set as Default* in it would write them back.

### IF-004: Unreal integration

Use `InterchangePythonPipelineBase` before creation; choose `set_enabled(False)` or
`set_skip_node_import()` only after real-engine verification.
Use `ImportSubsystem.on_asset_post_import`; check for an empty object after failed creation. Use `EditorValidatorBase` for save notifications and submission failure.
Configure the pipeline last manually; the tool must not rewrite `Config/*.ini`.

Tests run the adapter against `tests/fake_unreal.py`, which copies names and return values from the UE 5.5 Python
reference and the UE 5.1 source. It proves the adapter's logic, not engine behavior.

Before creation, the gate (`unreal_adapter/pipeline.py`):

- reads the name, material slots and source polygons of LOD0, and the size of a directly imported PNG or TGA.
  Bounding boxes, collisions and LOD counts can still change, so they stay unknown until after creation;
- assigns names (`unreal_adapter/assignment.py`) after every other check passed. It cannot see whether it runs for a
  reimport, so it asks the asset registry for the import folder and the folder of the asset. If an asset there comes
  from a file with the same name, or with the same ruleset `asset` (another version), the import may be a reimport.
  Then only the check after creation judges the name, and the import does not stop for it;
- on such an import it still sets a name that is free, which matters when a file is imported again as a new asset.
  In a real reimport, UE 5.1 restores the name of the existing asset (`InterchangeTaskCreateAsset.cpp`);
- never assigns the name of an existing asset, unless that asset certainly comes from the very same file. Paths
  relative to the source folder of the editor preferences, and files in plugins, cannot be compared;
- does not assign a name with characters that the engine replaces with `_`, and compares names as the engine writes them;
- stops a new import with UIV-N001 when the assigned name belongs to another asset, or when another asset of the import
  has or would get it. Assets of kinds without rules are not compared. A reimport with an unrelated new file
  can be stopped this way;
- neither assigns nor judges names while the registry is still loading, or in a folder with characters that the engine
  replaces, because it could miss an existing asset;
- matches overrides, exclusions and exceptions against the name that a new asset should get. On a reimport of an
  asset with another name, a pattern for that exact name does not match;
- counts source polygons. The engine may drop zero-area polygons, so a mesh just above the limit can be stopped
  although its final triangle count would pass;
- does not judge cube, volume and light profile textures, or assets that a pipeline already disabled;
- assumes that a plugin is directly under `Plugins`, because the pipeline receives only its mount name;
- leaves values that depend on the source file unknown when one import has several source files;
- refuses a `pipeline.toml` outside the Unreal project folder, because asset paths would not match its patterns;
- says so when a node cannot be disabled, instead of claiming that the import was stopped;
- writes to the Output Log and the report. It shows no notification with the reason, as IF-003 says.

After creation (`unreal_adapter/validator.py`, connected by `unreal_adapter/startup.py`):

- `on_asset_post_import` also covers Interchange imports and reimports (UE 5.1 `ImportSubsystem.cpp`). It receives no
  asset after a failed import;
- outside Interchange, some assets do not send it: reimports, and with the old FBX importer every mesh but the first
  and the materials (UE 5.1 `FbxFactory.cpp`). Data Validation finds their violations on save;
- measures LOD0 triangles, LODs, simple collision shapes, material slots and the bounding box. Texture sizes and
  skeletal mesh triangles come from the asset registry tags `Dimensions` (source size) and `Triangles`.
  Bounds extensions are not part of the size;
- does not judge light profiles and color curve atlases, which are textures only in name;
- judges a UDIM texture by the size of all its tiles together, because the tag has no tile size.
  Allow a larger size for its folder with an override;
- cannot count collisions while the game plays in the editor, so validating a mesh then gives UIV-X002;
- with Nanite, counts `NaniteTriangles`, because the ordinary count belongs to the reduced fallback mesh.
  Skeletal meshes have a Nanite setting since UE 5.5. They have this tag in UE 5.5.4; without it, the
  count becomes UIV-X002;
- a measurement that failed becomes UIV-X002. Zero triangles, zero LODs and negative counts are failures, not values;
- writes one report for each asset with findings, because the notification arrives for each asset separately;
- Data Validation measures again every time, fails on errors and on problems with the check itself, and does not
  claim to have validated assets without rules;
- `register()` must run when the editor starts. The `init_unreal.py` of the plugin does this.

The plugin (`plugin/`, built by `scripts/build_plugin.py`):

- contains this package and `pipeline-init` in `Content/Python`, so nothing has to be installed with `pip`. The editor
  adds that folder of every enabled plugin to `sys.path` and runs `init_unreal.py` in it (UE 5.5 documentation);
- shares one `sys.path` with the whole editor. If the project has another copy of either package there, the first one
  found is used by both;
- starts on the first tick of the editor (UE 5.1 `PythonScriptPlugin.cpp`). A commandlet may never tick; its imports
  would then not find the pipeline class. Confirm this before using the tool in automated imports;
- needs Python 3.11, so with an older engine it fails to load with a Python error before the self-diagnosis can run;
- must be removed from every stack before it is disabled. UE 5.1 logs an error for a pipeline that does not load and
  then uses it anyway (`InterchangeManager.cpp`), which can crash the editor;
- does not contain the pipeline asset, because an asset that one engine version saved does not load in an older one.
  The command `setup` creates it in the project;
- depends on the Python, Interchange and Data Validation plugins for the editor only, so a packaged game is not affected.
  Their names come from UE 5.1.

Self-diagnosis (`unreal_adapter/diagnosis.py`, `diagnose()`):

- logs one `OK`, `WARNING` or `ERROR` line for each condition and returns whether all of them are met;
- recognizes plugins by the classes they add, because the function that lists plugins needs another plugin;
- reads the pipeline stacks from `Config/DefaultEngine.ini`, because the UE 5.5 Python reference has no class for the
  Interchange project settings. The format follows `BaseEngine.ini` of UE 5.1. Overrides for one user or platform
  are not seen;
- requires this tool as the last pipeline of every stack, for content and for levels, because any stack can be chosen.
  The same holds for the separate lists that newer versions keep for single translators;
- treats settings that it cannot parse completely, and pipelines that it cannot load, as unprotected;
- reports the switches `Interchange.FeatureFlags.Import.*` that are off for everything, FBX, glTF, OBJ, PNG or TGA. A
  missing switch also reads as off. Only glTF may be missing, and only in UE 5.5: 5.5.4 has no switch for it and
  stops such a file. Other versions are not verified.

A reimport uses the pipelines stored in the asset (UE 5.1 `InterchangeManager.cpp`). Assets imported before this tool
was added are therefore reimported without the gate. The check after creation and Data Validation still see them.

### Interface stability (1.x)

From release 1.0.0 on, everything in this table stays compatible for the whole 1.x line, by semantic versioning.
Releases in 0.x may still change it. `tests/test_interface_stability.py` fails when something here changes.

| Contract | What stays |
| --- | --- |
| Settings | The table `[tool.ue-import-validator]` with the keys, value types, defaults and matching rules of IF-002. `config_version` accepts major 1 |
| Shared configuration | What is read as described in IF-001: prefixes, content folder and exclusions of the project |
| Rules | The IDs `UIV-N001`, `N002`, `S001`, `P001`, `L001`, `C001`, `T001`, `T002`, `M001`, `X001` and `X002`, what each one means, and its default severity: `warning` for T002 and X001, `error` for the others |
| Results | `pipeline-report` 1.0 with `tool` set to `pipeline-ue-import-validator`, and its folder `Saved/PipelineReports/ue-import-validator/` with the file names of IF-003 |
| Facts file | `ue-import-facts` 1.0 with the fields, units and required keys of `AssetFacts` |
| Command line | The commands and options of IF-003, and the exit codes 0, 1, 2, 3, 5 and 6 |
| Environment | `PIPELINE_UE_IMPORT_VALIDATOR_DISABLE=1` and `PIPELINE_INIT_LANG` |
| Names inside a project | The plugin `PipelineUeImportValidator`, the pipeline class `ImportValidatorPipeline`, and the asset `/Game/PipelineUeImportValidator/ImportValidator` that `setup` creates. Saved assets and settings of a project refer to them |
| Python | The names in `pipeline_ue_import_validator.core.__all__` with their signatures, fields and values; `load_configuration(start)`, `evaluate(facts, configuration)` and the class `Configuration` in `pipeline_ue_import_validator.evaluation`; `diagnose()` in `pipeline_ue_import_validator.unreal_adapter.diagnosis`; `__version__` |

The fields of `Configuration` are internal: pass it from one function to the other. Catch
`pipeline_init.errors.PipelineInitError` for invalid settings, and treat any other exception as a failed check.

A minor release may add rules, settings, options, commands, exit codes for new commands, asset kinds and optional fields.

- A new rule that can stop an import, or that can report an error, does nothing until a project sets it. The same is
  true for a new asset kind: not even its name is checked, although `Config/pipeline-init-unreal.json` may already have a
  prefix for it, such as `blueprint`. Apart from the cases named below, an update alone never stops the work of a team.
- A new field has a default. Readers of the results must accept unknown rule IDs, and code that uses the Python part
  must accept unknown asset kinds.
- A new settings key raises the minor of `config_version`. An older release rejects a file with that key, because a
  setting that is silently ignored would look like a check. The same is true for a new field and the `version` of the
  facts file. This tool adds no field to `pipeline-report`, whose format belongs to pipeline-init.
- A minor release may drop a version of Python or of Unreal Engine. The release notes name it, and a project that needs
  the old version stays on the release before.

A patch release changes none of this. It may correct a wrong measurement or a rule that did not work as described, so an
asset can get another result; the release notes say so. The same is true for a security fix that rejects unsafe input.

Not covered: the wording of messages and logs in both languages, the text output of all commands, the number of reports
that are kept, times and speed, the files that `check-assets` and `setup` exchange with the engine, and every module or
name that is not in the table. The plugin and the command line must have the same version.

## Safety principles

SEC-001–SEC-004: never execute configuration; read fixed-length PNG/TGA headers without decoding pixels.
Validate header ranges; corrupt or truncated headers become undetermined; damage after the header is not noticed. Do not accept user regexes;
bound path and type lengths. Clean up only report files named by this tool within its output directory.
SEC-005–SEC-006: keep only the stated runtime dependency; use Trusted Publishing without stored tokens.
This prevents mistakes, not hostile bypass: disabling the plugin removes enforcement.
Use only original test assets; do not redistribute UE code or bundled content.

## Testing strategy

Write core/config tests first. Test boundaries, exclusions, exceptions, naming, and unknowns.
Property tests must cover deterministic ordering and that relaxed limits add no limit violations (they can turn one into an undecided rule, UIV-X002). Integrate with real minimum/latest supported `pipeline-init`, CLI, and report-schema checks.
Fake UE tests cover stopping, source isolation, reimport safety, registration, and internal errors.
Fake tests are not engine evidence; correct the fake and reproduce failures before fixing engine differences.
CI must run ruff, strict mypy, tests, layer checks, and title checks across three OSes and Python 3.11–3.13.
NFR-009 requires at least 90% line and 80% branch coverage; fixtures must have no missed/false violations.
NFR-001–NFR-002 targets: core ≤10 ms/asset, config reload ≤100 ms, import overhead ≤200 ms/file.
Measure the first two in CI and overhead on the real engine; CI must finish within 10 minutes.
Record TC-101–TC-112 results and verified versions in `docs/ue-check.md`.

## Milestones

- **0.1.0:** TC-001–TC-014, TC-016–TC-020, TC-028–TC-032, TC-035 pass; facts work without UE.
  TC-010 covers only the limit here: counting slots from engine data needs the adapter and is tested in 0.2.0.
- **0.2.0:** TC-001–TC-036 pass and all required quality checks pass, against a fake engine.
  The plugin folder is not part of it.
- **0.3.0:** bilingual README, design, ADRs, security document, and demo are present;
  the README opening explicitly states UE 5.4+ is unverified.
- **0.4.0:** first trial in a real engine, with its fixes, and `check-assets`.
- **0.5.0:** `setup` replaces the steps by hand.
- **1.0.0:** TC-101–TC-112 pass on at least one UE 5.4+ version, with Git by means of the hook (TC-106); the contracts in
  [Interface stability](#interface-stability-1x) are frozen.

## Open questions to settle on a real engine

Confirm editor submission rejection with Perforce.
Confirm UE 5.4, versions after 5.5, Windows, and the assets of a real production.
If the Python pipeline cannot block creation, stop implementation and reconsider the blocking method.
