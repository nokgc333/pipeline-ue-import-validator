# Releasing

Publishing uses PyPI Trusted Publishing, so no token is stored. The workflow
[`release.yml`](../.github/workflows/release.yml) runs only when a GitHub Release is published.

## One-time setup (maintainer)

Do both steps before the first release. Without step 2, GitHub creates the environment itself, without a reviewer.

1. On PyPI, with an account protected by two factors, add a *pending publisher*: project
   `pipeline-ue-import-validator`, owner `nokgc333`, repository `pipeline-ue-import-validator`, workflow `release.yml`,
   environment `pypi`. The name is reserved only when the first publish succeeds.
2. On GitHub, create the environment `pypi` with a required reviewer, and allow only tags matching `v*`, because an
   upload cannot be undone.

## Each release

1. Open a `chore: release vX.Y.Z` pull request that changes the version in `pyproject.toml`, `uv.lock` and
   `src/pipeline_ue_import_validator/__init__.py`, and the status in both READMEs. If the output of the command line
   changed, run `uv run python scripts/make_demo_svg.py`.
2. After the merge, create the release from that commit. The notes must name the verified engine versions, or say
   that there are none:

   ```bash
   gh release create vX.Y.Z --target <SHA> --title vX.Y.Z --notes-file <FILE> --generate-notes --latest
   ```

3. The workflow checks the commit and the tag, builds the package and the plugin, and attaches the plugin to the
   release. It publishes to PyPI after the `pypi` environment is approved.
4. Install the published version in a clean folder and run the examples. Unpack the attached plugin and check its
   version.

## When something fails

A failed check publishes nothing, but the release and its tag already exist. Rerun failed jobs after a temporary error.
After a wrong tag or version, release the next patch version. A version on PyPI cannot be replaced; yank a broken one,
say so in its release notes, and publish a fixed one.
