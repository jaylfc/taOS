### Added
- `taos-display attach|detach|attached` verbs for remote-engine "attached" state: while set, taOS defers reloads and never re-enables disabled physical outputs.
- Per-virtual-output identity: HEADLESS outputs now key settings by stable `remote:<name>` (e.g. `remote:HEADLESS-1`) instead of collapsing to `Unknown Unknown Unknown`; existing `Unknown Unknown Unknown` config lines are migrated on first use.
- `parseOutputs` now retains inactive outputs (marked `active=false`) so the attached-state logic can skip them; `applyAll` skips inactive outputs and never rejects a mode for a disabled output.
