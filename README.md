# pipeline-ue-import-validator

English | [日本語](README.ja.md)

![CI](https://github.com/nokgc333/pipeline-ue-import-validator/actions/workflows/ci.yml/badge.svg)

Checks one asset at the moment it is imported into Unreal Engine, stops the import when it breaks a rule, and explains why.

## Status

Pre-alpha: repository foundation only; nothing usable yet.
The package currently exposes only `__version__`.

**Nothing has been verified in Unreal Engine 5.4 or later.**
The [design document](docs/design.md) lists what was only read in engine source or documentation.

## Planned features

- Seven checks: naming, scale, triangle count, LODs, collision, texture size, and material slots.
- Stop before creation: a source file with an error creates no assets.
- Check after creation: remaining errors are reported on save and rejected on editor submission.
- Clear messages: measured value, limit, and how to fix it, in English or Japanese.
- Shared rules: limits come from the `pipeline.toml` created by [pipeline-init](https://github.com/nokgc333/pipeline-init).
- Engine-independent core: the checks run and are tested without Unreal Engine.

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
