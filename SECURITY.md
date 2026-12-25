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

The part that runs inside Unreal Engine has not been verified in a real engine yet.

## Scope

The tool has no network access, no credentials and no personal data. It reads the project settings and the first bytes
of PNG and TGA files. It writes only reports, below `Saved/PipelineReports/ue-import-validator/` of the project.

Reports are in scope when they show that:

- a settings file, a facts file, an image or an asset name can run code;
- the tool writes, replaces or deletes anything other than its own reports, or follows a link out of the project;
- a small input makes the tool hang, use memory without a limit, or crash the editor;
- a broken input is reported as passed.

Out of scope:

- vulnerabilities in Unreal Engine itself, including its importers. Please report them to Epic Games;
- vulnerabilities in [pipeline-init](https://github.com/nokgc333/pipeline-init/security), which reads the shared
  settings. If you are not sure which of the two is affected, report the problem here;
- changes by someone who can already write to the project or to the Python environment.
