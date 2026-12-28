# CLAUDE.md

Loaded by the Claude CLI / Claude Code agent when present at the repo root.

## No workarounds (hard rule)

If something is missing, file a card for it and build it in taOS. No flag, config
edit, script or private agreement that a person installing taOS for the first time
would not get. Full text: [`CONTRIBUTING.md`](CONTRIBUTING.md) ("Design laws").

## Changelog fragments

A non-test change under `tinyagentos/` or `desktop/src/` requires a changelog
fragment in the same PR — `changelog.d/<pr>-<slug>.md` or
`changelog.d/tsk-<cardid>-<slug>.md` — or a `CHANGELOG.md` line.
The single-source rule lives in [`docs/changelog-fragments.md`](docs/changelog-fragments.md)
and is summarized in [`CONTRIBUTING.md`](CONTRIBUTING.md) (the "Documentation gate" section).
