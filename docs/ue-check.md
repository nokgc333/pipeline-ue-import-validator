# Checks in a real Unreal Engine

The tests of this repository use a fake engine. This page records what was tried in a real one, and what was not.

| Item | Value |
| --- | --- |
| Engine | Unreal Engine 5.5.4 (40574608) with its Python 3.11.8 |
| System | macOS 26.3, Apple M2. The editor was in Japanese |
| Date | 2026-12-26 |
| Settings | [examples/pipeline.toml](../examples/pipeline.toml) in an empty project |
| Tool | 0.3.0 with the fixes that came after it |

No other engine version and no other system has been tried. Most imports ran through Python (`AssetImportTask`),
not through the import dialog. The test files are cubes and a sphere made for this check, not production assets.

## Results

9 of 12 passed, 2 passed in part, and 1 was not tried.

| Test | What must happen | Result | What was seen |
| --- | --- | --- | --- |
| TC-101 | An FBX file with an error creates no asset | Passed | Files with 5 material slots and with 119,400 triangles left an empty folder. So did a glTF file |
| TC-102 | A good FBX file is imported as usual | Passed | A static and a skeletal mesh got the same assets as without the tool, except for the names |
| TC-103 | A reimport with an error does not change the asset | Passed | The mesh kept 1 material slot when its file changed to 5, also with `reimport_asset` |
| TC-104 | A PNG file that is too large creates no texture | Passed | 8,192 px with a limit of 4,096 px. The editor showed its own notification of a failed import |
| TC-105 | Errors found after creation are reported on save | In part | The validator is registered, and validating for a save fails for a mesh of 0.1 cm. Nobody saved such an asset by hand |
| TC-106 | The editor refuses to submit | Not tried | Needs a project with revision control |
| TC-107 | Imports without Interchange reach the check after creation | Passed | The legacy FBX importer created the asset, and its errors were reported |
| TC-108 | The shared reader and the core run in the engine's Python | Passed | `diagnose()` returned true |
| TC-109 | The notification and the message log are in Japanese | In part | The Output Log is. The tool has no notification or message log of its own |
| TC-110 | Sizes and triangles are right | Passed | The values equal those that the engine records for its Content Browser: 100 cm and 12 triangles for a cube of 1 m, and 119,400 for the sphere, before and after creation. Nanite was on, and its reduced mesh of 256 triangles was not counted |
| TC-111 | Switching the tool off restores imports; it adds at most 200 ms for each file | Passed | All files were imported with the switch. The good FBX file took 43 ms with the tool and 31 ms without it |
| TC-112 | Assigned names keep the references | Passed | `crate.fbx` became `SM_crate`, which used the new `M_crate_mat0` |

The installation steps were done by hand for 1 of the 11 pipeline lists. A script filled all of them in the project of
the other tests.

## Differences from what was expected

- UE 5.5.4 has no switch `Interchange.FeatureFlags.Import.GLTF`, so the self-diagnosis could never succeed. Fixed.
- A commandlet has no `StaticMeshEditorSubsystem` until the module `StaticMeshEditor` is loaded. Fixed.
- An editor that the launcher starts on a Mac has no `LANG`, so its messages were in English. Fixed.
- The project settings are saved only for the current user until *Set as Default* is clicked.
- UE 5.5.4 has 11 pipeline lists, because some file formats have their own. Each one needs the pipeline of this tool.
