### Added

- `taos-stream start --blank`: switch the physical monitors off while streaming (default off). The restore
  record is written before the first disable, outputs are brought back on stop/SIGTERM/kill -9, and this is
  blanking, not a session lock: `status --json` reports `"blanked"` and `"locked": false`.
