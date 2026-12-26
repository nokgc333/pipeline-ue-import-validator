# Security policy

## Supported versions

Only the latest release receives security fixes.

## Reporting a vulnerability

Please do not open a public issue for a vulnerability. Use GitHub's private reporting instead:

1. Open the [Security tab](https://github.com/nokgc333/pipeline-ue-import-validator/security) of this repository.
2. Choose **Report a vulnerability** and describe the problem.

Include the version, your operating system, the version of Python or Unreal Engine, the smallest input that
reproduces the problem, and the effect you observed. Do not attach assets that you may not share.

One person maintains this project, so there is no guaranteed response time. A confirmed vulnerability is fixed in a
new release, and you may be credited in the release notes if you wish.

## What this tool is not

**It prevents mistakes, not attacks.** Anyone who can edit the project can turn it off: with an environment variable,
by disabling the plugin, by changing the pipeline stacks, or by raising a limit. Files that never pass through an
editor are not checked. Do not use it as an access control.

The part that runs inside Unreal Engine has been tried in UE 5.5.4 only.

## Scope

The tool has no network access and handles no credentials. It reads the project settings, which can contain the names of
approvers, and the first bytes of PNG and TGA files. In the project, the only files it writes or deletes are its own
reports, below `Saved/PipelineReports/ue-import-validator/`, except for the command `setup --write`: it changes the
Interchange settings in `Config/DefaultEngine.ini`, keeps the old file below `Saved/PipelineUeImportValidator/`, and
creates one asset below `Content/PipelineUeImportValidator/`. The command `check-assets` starts Git, and both commands
start the engine program that the caller names, without a shell. They exchange files with the engine in a new temporary
folder, which they delete afterwards. In the editor, the tool also disables the assets of a stopped import before they are created, and names new
assets if `new_asset = "assign"`.

Reports are in scope when they show that:

- a settings file, a facts file, an image or an asset name can run code;
- the tool changes a file or an existing asset in any other way, or writes or deletes through a link that leaves the
  project;
- a small input makes the tool hang, use memory without a limit, or crash the editor;
- a measurement that is missing or outside the valid range is reported as passed, although `on_unknown` is not
  `"warning"`. Only the header of an image is read before creation, so damage in the pixels is not noticed.

Out of scope:

- vulnerabilities in Unreal Engine itself, including its importers. Please report them to Epic Games;
- vulnerabilities in [pipeline-init](https://github.com/nokgc333/pipeline-init/security), which reads the shared
  settings. If you are not sure which of the two is affected, report the problem here;
- changes by someone who can already write to the project or to the Python environment.
