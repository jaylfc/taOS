# The root maintenance runner

The taOS controller runs as an unprivileged account (`User=taos`) and cannot
change the host: it cannot write `/usr/local/bin`, `/etc/systemd`, or upgrade
root-installed services. A small root-owned runner does those things instead.

- Runner: `scripts/taos-maint` (installed to `/usr/local/sbin/taos-maint` by
  `scripts/install-maint.sh`).
- Triggered by systemd (`scripts/systemd/taos-maint.path` +
  `taos-maint.service`) and by the controller dropping a `*.req` file in
  `/var/lib/taos-maint/trigger/`.
- Client: `tinyagentos/maint.py` (the controller side). It can only ASK the
  runner: it passes no step name, path, or argument.
- Signed manifest: `maint/manifest.json` + `maint/manifest.json.sig`, built and
  signed with `scripts/maint-sign.sh`. The runner refuses anything the release
  key did not sign, and refuses a step whose bytes are not the signed ones.
- Steps: `maint/steps/*.sh`. Each is a `check | apply | verify | rollback`
  script with a `# TAOS-MAINT-STEP-VERSION: N` line. The runner stages a
  root-only copy, runs check, and only applies when check fails; a failed apply
  rolls back.
- A step runs once per version. A step with the line
  `# TAOS-MAINT-STEP-RECHECK: always` is checked again on every run and applied
  again when its check fails. Use it for files that must stay in step with the
  machine, never for a one-time migration. A runner installed before this line
  existed ignores it and applies the step once per version, until
  `scripts/install-maint.sh` is run again.

## Steps

### qmd-upgrade-2.8.3

Brings the host memory service (qmd) to the release that keeps one index per
caller apart. See `docs/agent-qmd-serve-setup.md`.

### stop-artifacts-refresh

Refreshes the two root-owned graceful-stop files a service-user controller
cannot write itself:

- the stop script (the unit's `ExecStop` target) in `/usr/local/bin`, and
- the no-drain drop-in next to the unit
  (`10-taos-no-drain-on-restart.conf`).

System scope only. The step runs as root; the service user owns
`~/.local/bin` and `~/.config/systemd/user` and could swap a folder or file
there for a link between commands, so root would write where that user
chooses. It is also not needed: in user scope the controller can write these
files itself.

Together they make a controller restart keep the agents' work instead of
draining them; only a real shutdown or reboot drains.

The step carries its own base64 copy of the stop script and derives the drop-in
from the unit's own `ExecStop` lines (clear ours, keep the operator's). It never
reads, sources, or executes anything from the install tree: a root runner that
ran the tree's code would execute the tree with root privileges. The only
install-tree path it touches is the unit file, which it READS (never executes)
to derive the drop-in. It writes atomically (temp file + rename, root-owned
0755/0644), runs `systemctl daemon-reload` only when it wrote or removed a
file, and logs what it changed. Each apply starts from an empty backup
directory, so a rollback never puts back a backup an older run left behind.

It is rechecked on every run: an `ExecStop=` line the owner adds to the unit
later must reach the drop-in, or the drop-in keeps clearing it.

The controller update hands this step to the runner whenever the installed stop
files differ and the controller cannot write them itself; see
`docs/agent-manual/06-updates-privacy.md`.

## Adding a step

1. Write `maint/steps/<step-id>.sh` with the `check | apply | verify |
   rollback` contract and a `# TAOS-MAINT-STEP-VERSION: 1` line. Take inputs
   only from the runner's environment (`TAOS_ROOT_PREFIX`, `TAOS_SERVICE_USER`,
   `TAOS_DATA_DIR`, `TAOS_STATE_DIR`, `TAOS_CONF_DIR`), never from the caller.
2. Run `scripts/maint-sign.sh build` to regenerate `maint/manifest.json` (it
   bumps `seq` when a step's bytes or version change).
3. `scripts/maint-sign.sh check` must pass in CI.
4. The release signer runs `scripts/maint-sign.sh sign <key-id>` to produce
   `maint/manifest.json.sig`. The builder never holds the signing key.
