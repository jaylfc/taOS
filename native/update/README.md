# The native desktop updater (`taos-desktop-update`)

What Settings > Software update drives. Python standard library only; installed in `/usr/lib/taos/update`
by the `taos-update` package. It is the desktop provider of the planned updates engine.

## What may be installed

Only a build our CI attested: `update-manifest.json` with a GitHub build attestation of
`.github/workflows/native.yml` at `refs/heads/native`, trigger `push`, checked with cosign against
`trusted_root.json` (the public Sigstore roots; works offline). The predicate type and subject are checked by
`verify.py` itself because cosign 2.5.0 does not enforce `--type`. A build number at or below the installed one
is never offered or installed. There is no unsigned install.

## Modules

| File | Job |
|---|---|
| `config.py` | fixed origin and paths; no caller or environment variable changes them |
| `manifest.py`, `verify.py`, `fetch.py` | what is offered, whether it is ours, downloading it |
| `check.py`, `status.py` | the read-only verbs, `installed.json`, `state.json`, `history.jsonl` |

Tests: `python3 -m pytest native/update/tests` (fake root, fake release server, fake cosign).
