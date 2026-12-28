### Added

- `scripts/install-worker.sh` has a new in-place mode for Linux: `TAOS_WORKER_MODE=in-place bash install-worker.sh http://<controller>:6969`. It joins the machine to a controller through the join-in-place daemon, running as a dedicated `taos` system user (no password, no login shell), instead of building the privileged worker LXC. It creates no storage pool, runs no `incus admin init`, `incus storage` or `incus launch`, writes no nftables rule and installs no bundled Ollama; any existing incus pools and containers are left untouched and the installer says so. Why: team machines run their containers directly on the host, unprivileged (tsk-4dfk6e).
- How to use it: pass the controller URL (required in this mode). The installer clones into `/opt/tinyagentos` (override with `TAOS_INSTALL_DIR`), keeps state in `/var/lib/taos-cluster-worker/state`, then pairs in the foreground so the PIN shows on your terminal; enter it in taOS > Cluster > Add worker. The systemd unit `tinyagentos-worker` then starts as `User=taos`. `TAOS_INCUS_PORT` (30000-32767 only, otherwise the installer stops and names the range) adds `--incus-port` to the unit and records the port in `/etc/taos/ports.tsv` once. The agent path is the same script, non-interactive after the PIN.
- The worker command gains `--pair-only` (pair in the foreground, exit 0, never register; exits at once if already paired) and `--no-incus-enroll` (join-in-place registers, heartbeats and advertises engines but leaves the host's incus configuration alone and skips remote enrollment, logging the skip).

### Changed

- The deploy-helper sudoers drop-in is now written for the worker user (`taos` in in-place mode, the installing user otherwise) and still allows exactly one helper path, never full sudo.
- The Linux phase dispatch in the installer is now a function (`dispatch_phase`); the default `lxc` mode behaves as before.

### Security

- `taos` is deliberately not added to `incus-admin` and the unit has no `SupplementaryGroups=`: that group is root in practice. Incus enrollment is off by default in in-place mode (`TAOS_INCUS_ENROLL=1` opts in) until incus token generation moves to a root-helper action (tsk-yqnv6q).

### Upgrade and rollback

- Existing lxc-mode installs are unaffected (`TAOS_WORKER_MODE` defaults to `lxc`). To roll back an in-place install: `sudo systemctl disable --now tinyagentos-worker` and remove `/etc/sudoers.d/taos-worker`; engines and incus containers keep running. Linux only; macOS and Windows installers are unchanged.
