# Checks in a real Unreal Engine

The tests of this repository use a fake engine. This page records what was tried in a real one, and what was not.

| Item | Value |
| --- | --- |
| Engine | Unreal Engine 5.5.4 (40574608) with its Python 3.11.8 |
| System | macOS 26.3, Apple M2. The editor was in Japanese |
| Date | 2026-12-26 |
| Settings | [examples/pipeline.toml](../examples/pipeline.toml) in an empty project |
| Tool | 0.4.0, or 0.3.0 with the fixes that 0.4.0 contains. `setup` and the props below are from 0.5.0. The last section is 1.0.0 |

No other engine version and no other system has been tried. Most imports ran through Python (`AssetImportTask`),
not through the import dialog. The files of the 12 tests are cubes and a sphere. The props below are closer to
production, but they were made for this check too.

## Results

All 12 passed, 1 of them only with a Git hook. After these checks, the maintainer changed what two of them ask for to
what was possible in this engine: with Git, TC-106 needs the hook, and TC-109 no longer asks for the
reason of a stopped import in a notification or the message log.

| Test | What must happen | Result | What was seen |
| --- | --- | --- | --- |
| TC-101 | An FBX file with an error creates no asset | Passed | Files with 5 material slots and with 119,400 triangles left an empty folder. So did a glTF file |
| TC-102 | A good FBX file is imported as usual | Passed | A static and a skeletal mesh got the same assets as without the tool, except for the names |
| TC-103 | A reimport with an error does not change the asset | Passed | The mesh kept 1 material slot when its file changed to 5, also with `reimport_asset` |
| TC-104 | A PNG file that is too large creates no texture | Passed | 8,192 px with a limit of 4,096 px. The editor showed its own notification of a failed import |
| TC-105 | Errors found after creation are reported on save | Passed | A mesh of 0.1 cm was saved by hand. The message log opened with the reason in Japanese, and the asset was saved |
| TC-106 | The editor refuses to submit, with Git by means of the hook | Passed with a Git hook | *Submit Content* committed the same mesh, because the editor never called Data Validation. With [examples/pre-commit](../examples/pre-commit) the same submission created no commit. Perforce was not tried |
| TC-107 | Imports without Interchange reach the check after creation | Passed | The legacy FBX importer created the asset, and its errors were reported |
| TC-108 | The shared reader and the core run in the engine's Python | Passed | `diagnose()` returned true |
| TC-109 | The reasons are in Japanese: in the Output Log after a stopped import, in the message log on save | Passed | Both were. The notification of the failed import comes from the editor and has no reason |
| TC-110 | Sizes and triangles are right | Passed | The values equal those that the engine records for its Content Browser: 100 cm and 12 triangles for a cube of 1 m, and 119,400 for the sphere, before and after creation. Nanite was on, and its reduced mesh of 256 triangles was not counted |
| TC-111 | Switching the tool off restores imports; it adds at most 200 ms for each file | Passed | All files were imported with the switch. The good FBX file took 43 ms with the tool and 31 ms without it |
| TC-112 | Assigned names keep the references | Passed | `crate.fbx` became `SM_crate`, which used the new `M_crate_mat0` |

The installation steps were done by hand for 1 of the 11 pipeline lists. A script filled all of them in the project of
the other tests.

The command `setup` of 0.5.0 was tried in new projects on the same day:

- `setup --write` filled all 11 lists and created the asset in 21 seconds. The self-diagnosis succeeded, an FBX file with
  too many triangles was stopped, and a good one was imported. A second run changed nothing;
- `setup --remove --write` emptied all 11 lists of the pipeline and left the asset;
- in a project that was set up by hand, there was nothing to change;
- a read-only settings file, and other lists in `Saved/Config` or `Config/UserEngine.ini` that were put there for the
  test, were refused without a change of the lists;
- the engine itself changed line endings and added a section for its Android file server to `DefaultEngine.ini` of a
  new project. It did the same without this tool.

## Props with textures and several LODs

Thirteen files from Blender 4.5.3: twelve FBX files and one glTF file. Most are a barrel of 40,222, 20,160 and 10,248
triangles with two materials, six embedded textures and a collision hull. The others are sets of three props and a
skinned mesh. Limits are those of the example settings, such as 50,000 triangles.

| File | What was seen |
| --- | --- |
| A good barrel, with and without type prefixes; a set of three props; a glTF file | Imported. The LODs together have more triangles than the limit, but only LOD0 counts |
| A skinned mesh with three LODs of 70,336, 30,368 and 10,248 triangles, limit 80,000 | Imported |
| 60,444 triangles, or 5 material slots | Stopped, nothing was created |
| A set in which one of three props has 60,444 triangles | Stopped as a whole |
| An embedded texture of 8,192 px, or a barrel of 90 m | Created and reported as an error |
| An embedded texture of 1,000 px | Created with a warning |
| Two LODs, with Nanite off | Created and reported as an error |
| No collision hull, with the engine's own collision off | Created and reported as an error. The hulls named `UCX_` of the others were counted |
| The file of a good barrel replaced by one with an error | The mesh, its materials and its textures did not change |

The measured triangles equal those that Blender had. `check-assets` ended with 0 for the saved barrel and with 1 for the
barrel of 90 m. Three files were also imported by hand through the import dialog: two good ones, and one with an error,
which was stopped.

## Differences from what was expected

- The import dialog runs the pipelines for a preview when it opens, before the folder of the import is known. The tool
  took that for an import and logged an internal error, although the import itself worked afterwards. Fixed in 1.0.0.
- With the default import settings, UE turns Nanite on and creates a collision itself. The checks of LODs and collision
  then find nothing, because Nanite meshes are exempt and the collision is there.
- No Python function was found that tells the size of a texture that comes with an FBX or glTF file before it is
  created.
- A reimport with fewer LODs kept the old third LOD. The engine did the same without this tool.

- UE 5.5.4 has no switch `Interchange.FeatureFlags.Import.GLTF`, so the self-diagnosis could never succeed. Fixed.
- A commandlet has no `StaticMeshEditorSubsystem` until the module `StaticMeshEditor` is loaded. Fixed.
- An editor that the launcher starts on a Mac has no `LANG`, so its messages were in English. Fixed.
- The editor did not validate the submission with Git. Its check before a submission takes a changelist of the revision
  control, and with Git the editor showed none. Errors found after creation therefore did not stop a commit. The new
  command `check-assets` stops it in a Git hook: after 11 seconds in a terminal, also while the editor was open, and
  after 70 seconds for a submission from the editor, which showed no reason.
- The engine's own command `-run=DataValidation` validates before it loads the Python part of any plugin. It ends with
  success although assets have errors, so it is no gate for this tool. A Python script that starts the same validation
  with `-run=pythonscript` ended with 1 for the mesh of 0.1 cm and with 0 for a good one.
- No Python function was found that writes to the message log or shows a notification of an event. A search of all
  names in the module `unreal` found only dialogs, the progress of editor utility tasks, and notifications of phones.
- The project settings are saved only for the current user until *Set as Default* is clicked.
- UE 5.5.4 has 11 pipeline lists, because some file formats have their own. Each one needs the pipeline of this tool.

## Release 1.0.0

The plugin and the command line that were built for this release were tried again in UE 5.5.4 on the same day:

- in a project of 0.5.0, only the plugin was replaced. The thirteen props gave the same assets, names and stopped files;
- `setup --write` in a new project, three reimports with an error or fewer LODs, and `setup --remove --write`;
- a PNG file of 8,192 px was stopped, and the environment variable switched the checks off;
- the Git hook refused a commit with a mesh of 90 m and accepted one without errors;
- through the import dialog, a file with an error was stopped with one message, and a good one was imported with its
  new names. The dialog itself logged no error.

The other tests of the table above were not repeated.
