### Fixed

- **taOSmd update: memory store guard (tsk-vwgyte)** -- the controller update
  path no longer starts a newer taOSmd against a memory store it cannot safely
  open. Before pulling and restarting, it probes the store with taOSmd's own
  probe contract (exit codes, not a guessed file format). An old-format store is
  converted first; if the conversion does not complete, or the store still cannot
  be opened, the update is refused with a clear error instead of booting a
  mismatched service. The guard runs on the update/restart route only and is
  gated by the existing admin-or-local-token check.