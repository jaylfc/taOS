### Added

- **Deployer: idmap subid preflight (tsk-amwu6a)** -- before a local agent
  deploy, the controller now checks that `/etc/subuid` and `/etc/subgid` grant
  root a range covering the host UID that incus maps container root to
  (`raw.idmap "both <uid> 0"`). When the range is missing, newuidmap refuses the
  mapping and the container never starts, which surfaced as the opaque
  "Instance is not running" about 34s into the deploy. The preflight fails fast
  with a clear one-line fix (add `root:<uid>:1` to each file, restart incus,
  redeploy) instead of the timeout, and creates no container. Root controllers
  and remote deploys skip the check.

### Fixed

- **install-server: grant the incus idmap subid range (tsk-amwu6a)** -- the
  server installer now adds `root:<taos-uid>:1` to `/etc/subuid` and
  `/etc/subgid` (idempotently, via `TAOS_SUBUID`/`TAOS_SUBGID` overrides for
  testing) so the `taos` service account can launch agent containers, and
  restarts incus only when a line was actually added. Previously a fresh install
  left the range unset and the first agent deploy hit the newuidmap refusal.