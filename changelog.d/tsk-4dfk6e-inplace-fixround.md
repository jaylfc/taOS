### Fixed

- **install-worker in-place: three rehearsal bugs (#4901 fix round)** — the
  in-place worker install never completed on a real host. Three defects, all
  found by running the shipped `scripts/install-worker.sh` top to bottom:
  1. `ensure_taos_user` was called 76 lines before its definition, so the
     in-place flow died with `command not found` (exit 127) before pairing.
     The in-place function block now sits above its first caller.
  2. `clone_or_update_repo` moved a pre-existing `INSTALL_DIR` aside with a
     plain `mv`, which fails when the dir is root-owned (the in-place host
     prep chowns it before the `taos` user exists). An empty dir is now left
     for `git clone` to fill, and a non-empty one is moved aside with a sudo
     fallback, so the clone never aborts.
  3. The foreground pairing ran Python without `PYTHONUNBUFFERED`, so on a
     run with no tty (file, pipe, or ssh without a tty) the pairing PIN was
     stranded in the stdio buffer while the step blocked waiting for the
     admin. The pairing `runuser` env now sets `PYTHONUNBUFFERED=1`, and the
     PIN printer flushes before the poll loop.
- **install-worker in-place: no sudoers drop-in yet** — `install_linux_systemd_in_place`
  no longer calls `install_deploy_helper`, so no `/etc/sudoers.d/taos-worker`
  is written in in-place mode. The narrow helper allow-list (tsk-yqnv6q) is
  not built; remote engine installs arrive with it. The installer logs why.
- **install-worker in-place: state dir guard** — `TAOS_WORKER_STATE_DIR` may
  only point inside `/var/lib/taos-cluster-worker/` or an `/opt` subpath;
  anything else is refused rather than silently installed into an arbitrary
  path. The state dir holds the worker signing key and is chowned to `taos`.
- **install-worker in-place: re-run is safe** — on a re-run the worker unit is
  stopped before `INSTALL_DIR` is reclaimed (so the daemon is not running out
  of a tree about to be git-reset / chowned) and restarted at the end on the
  new tree.
- **install-worker in-place: benchmark skipped** — the first-boot benchmark
  runner does not register the worker (it posts an unsigned report); in-place
  pairing registers properly, so the benchmark is skipped there and runs
  later from the Cluster app.

### Tests

- `tests/test_install_worker_in_place.py` gains full-script top-to-bottom
  runs (real `install-worker.sh`, every host command stubbed on PATH) that
  reproduce all three rehearsal bugs and prove the fixes; plus unit tests for
  the state-dir guard, the benchmark skip, the no-sudoers rule, the clone
  move-aside, and the re-run stop/restart.
- `tests/test_join_in_place.py` gains a test that the pairing PIN is flushed
  before the poll loop (not stranded in a non-tty buffer).

### Docs

- `tinyagentos/worker/README.md`, `README.md` (join-in-place section) and
  `docs/agent-coordination.md` updated for the in-place installer: the state
  dir guard, the no-sudoers rule (remote engine installs wait for the helper
  allow-list), the re-run stop/restart, and the benchmark skip.