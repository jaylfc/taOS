### Fixed

- `taos-stream start --blank`: the full restore record (window placement included) is now written before the
  first disable, so a `kill -9` mid-loop still puts every output and window back. `--blank` no longer switches
  off another engine's live virtual output, and windows are matched by con_id so two windows of the same app
  return to their own outputs. The stream-e2e CI job now installs `foot`, so the window tests actually run.
