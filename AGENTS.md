# AGENTS.md

Harness-agnostic entry point: read by any agent harness that loads `AGENTS.md`
(kilo, opencode, Claude, Cursor, ...).

## No workarounds (hard rule)

If something is missing, file a card for it and build it in taOS. No flag, config
edit, script or private agreement that a person installing taOS for the first time
would not get. Full text: [`CONTRIBUTING.md`](CONTRIBUTING.md) ("Design laws").

## Changelog fragments

A non-test change under `tinyagentos/` or `desktop/src/` requires a
`changelog.d/<pr>-<slug>.md` fragment (or a `CHANGELOG.md` line) in the same
PR. The single-source rule lives in [`docs/changelog-fragments.md`](docs/changelog-fragments.md)
and is summarized in [`CONTRIBUTING.md`](CONTRIBUTING.md) (the "Documentation gate" section).
