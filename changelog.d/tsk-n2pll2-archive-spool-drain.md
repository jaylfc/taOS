### Fixed

- Archive spool drain now preserves failed events on append-back errors, replays draining files without stale-index skips, restores tagged spool values, and runs startup/periodic drains off the request path.
