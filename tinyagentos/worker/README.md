# TinyAgentOS Worker

Cross-platform worker app that connects a machine's compute resources to a TinyAgentOS controller. Runs as a system tray icon on desktops or headless on servers.

## Installation

```bash
# From PyPI (when published)
pip install tinyagentos[worker]

# From source
cd taOS
pip install -e ".[worker]"
```

The `worker` extra installs `pystray` and `Pillow` for the system tray GUI. These are not needed for headless mode.

## Usage

### Desktop (system tray)

```bash
python -m tinyagentos.worker http://your-server:6969
```

This places a small green icon in the notification area. The menu shows the worker name and connection status, with a Quit option.

### Headless (servers, Raspberry Pi, etc.)

```bash
python -m tinyagentos.worker http://your-server:6969 --headless
```

No GUI dependencies required. Runs until interrupted with Ctrl+C.

### Custom worker name

```bash
python -m tinyagentos.worker http://your-server:6969 --name "gpu-box-01"
```

Default name is the machine's hostname.

### Join in place (no worker LXC)

A machine that already runs engines (a desktop with a GPU box, a review
node, an image-generation server) can join a controller as a worker in
place, without the privileged worker LXC that `scripts/install-worker.sh`
builds:

```bash
python -m tinyagentos.worker http://your-server:6969 --join-in-place
```

The daemon pairs over the existing manual-PIN flow (it prints this
machine's address and a pairing PIN; the controller owner types both into
taOS > Cluster > Add worker), registers with the controller, and advertises
the engines already running on the host, discovered live by the worker
agent's backend probe (defaults, `TAOS_EXTRA_BACKENDS`, and the worker
manifest). It then puts this machine's incus HTTPS listener on a
safe-range port (default 30900; override with `--incus-port`) bound to ONE
address - the local address the controller reaches this machine on
(override with `--incus-address`; a wildcard is refused) - and enrolls
it as a controller remote with a pinned certificate, so the controller can
manage this machine's incus containers. An existing `core.https_address`
pointing elsewhere is not clobbered (pass `--replace-incus-listener` to
replace it). No root, no LXC, no `install-worker.sh`.

Enrollment needs the worker registered first, so the daemon registers
before it enrolls; if the controller's incus-enroll route rejects the call
the machine still pairs and advertises engines. On hosts without incus
(macOS, Windows) the enrollment step is skipped and reported, and pairing +
engine advertisement still work.

Once enrolled, the controller can list the incus containers already running
on this machine: `GET /api/cluster/workers/<name>/instances` (admin or local
token) returns each instance with a `managed` flag: true when the name
matches a taOS-deployed agent/app container record, false for everything
else, so the owner can see the pre-existing containers and adopt them. The
endpoint is read-only (only `incus list` is issued) and answers `409` when
the worker has no enrolled incus remote.

Flags added for the installer path (tsk-4dfk6e):

- `--pair-only` pairs in the foreground (prints the PIN), then exits 0
  without registering or starting the daemon. A machine that already holds a
  signing key in its state dir is checked once with the hub: an accepted key
  exits 0 at once, a refused key starts a new pairing, and a hub or clock
  error exits with the reason and no new pairing.
- `--no-incus-enroll` registers and heartbeats and advertises engines, but
  leaves this host's incus configuration alone (no listener change, no
  enrollment) and logs that it was skipped.

#### Installer: `TAOS_WORKER_MODE=in-place` (Linux)

```bash
TAOS_WORKER_MODE=in-place bash scripts/install-worker.sh http://your-server:6969
```

Installs the join-in-place daemon as a systemd service running as the
`taos` system user (no password, no login shell, no group grants). No worker
LXC, no new storage pool, no `incus admin init` / `incus launch`, no
nftables rule and no bundled Ollama; existing incus pools and containers are
left alone. Defaults: install dir `/opt/tinyagentos`, state dir
`/var/lib/taos-cluster-worker/state` (both overridable: the install dir must
resolve to `/opt/<name>`, the state dir to `/var/lib/taos-cluster-worker/<x>` or
`/opt/<x>/<y>`, never inside the install dir; `..` and anything else is refused
before the installer touches disk). The state dir must not be a symlink, its
parent stays owned by root, every folder above it must be a real folder (not a
symlink), root-owned and not writable by other users, and an existing populated dir that `taos` does not
own is refused rather than taken over. An install dir that another service's
unit points at (a taOS server checkout on the same host, its firewall or quota
units), by its own path, through any symlink to it, or through a link inside it, is refused too
(the installer reads every unit file in /etc/systemd/system, /lib/systemd/system and
/usr/lib/systemd/system as root and refuses if one cannot be read; this is a best-effort scan
that does not see /run, user units or cron, so use a folder of its own): set `TAOS_INSTALL_DIR` to a folder of its own. The state dir is mode 0700 and the unit runs with `UMask=0077`, and the
signing key is created 0600, so nothing in it is readable by other accounts. The
controller URL is required. Pairing runs in the foreground as `taos` (the PIN
shows on the installer's terminal) before the service starts. The unit passes
`--no-incus-enroll` unless `TAOS_INCUS_ENROLL=1`. `TAOS_INCUS_PORT`
(30000-32767 only) adds `--incus-port` and a line in `/etc/taos/ports.tsv`.
In-place writes no sudoers drop-in and installs no deploy helper yet: remote
engine installs arrive with the narrow helper allow-list (tsk-yqnv6q). On a
re-run the unit is stopped before the install dir is reclaimed and restarted
at the end. Rollback: `systemctl disable --now tinyagentos-worker`.

Design note: `docs/design/join-in-place-worker-mode.md`.

### GPU memory in the heartbeat

Every heartbeat (every `WORKER_HEARTBEAT_INTERVAL_S`, 5 s) carries two GPU
views, built in `heartbeat_gpu.py`:

- `free_vram_mb` / `used_vram_mb`: one figure for the machine, kept for older
  controllers.
- `gpu_devices`: one row per card the worker can probe, any vendor (NVIDIA
  through nvidia-smi, AMD through rocm-smi, Intel through sysfs), with `id`
  (the lease resource the card backs, such as `gpu-cuda-1`), `uuid`, `vendor`,
  `index`, `name`, `total_mb`, `used_mb`, `free_mb` and `measured`, plus
  `gpu_devices_age_ms`. The controller admits a GPU lease against the named
  card's own free memory. A card whose memory cannot be read is sent with
  `measured: false` and null figures, never as 0.

### Live figures in the heartbeat

`stats` holds what the Activity view shows of this machine: load of each core,
memory, every graphics card (load, memory, temperature, watts), NPU,
temperatures, real drives and network. `heartbeat_stats.py` measures at most
every 5 s in a thread of its own, so a slow reader never delays a heartbeat;
`stats_age_ms` says how old the figures are. A figure that cannot be read is
null, never 0.

### Disk inventory in the heartbeat

Every heartbeat also carries `hardware.disks`, a read-only inventory of the
machine's drives built by `worker/disk_inventory.py` from a single
`lsblk -J -b` call (refreshed at most every 60 s, and the refresh runs in a
worker thread so a slow `lsblk` never blocks the worker's event loop). Each
entry has `id` (a sha256 of the disk's serial, or of its name when there is no
serial, first 12 hex characters), `model`, `size_bytes`, `rotational`,
`transport`, and `partitions` (each with `fstype`, `mountpoints` (list of
strings), `avail_bytes`, `use_pct`). The raw serial and device name are never
sent, so the inventory cannot leak drive identities; older controllers ignore
the unknown `disks` key, so registration keeps working against them. The list
is capped at the controller's limit (`MAX_DISK_INVENTORY_ENTRIES`, 64, one
shared constant with `routes/cluster_body_checks.py`): an over-long inventory
is cut before sending and the cut is logged once, so a machine with many
drives never fails registration. The controller rejects a `disks` list over
the cap or with malformed rows (400).

### NVIDIA driver install (Debian)

When `scripts/install-worker.sh` detects an NVIDIA card on the PCIe bus with
the kernel module not loaded, on Debian it installs the proprietary driver
itself (the owner's rule: the user never types a command). This step runs on
in-place installs (`TAOS_WORKER_MODE=in-place`); the default LXC worker install
does not reach it yet (card tsk-f5njbo). The installer:

- refuses when Secure Boot is enabled (the driver needs a signed module), and
  prints the manual advice instead. The state comes from `mokutil --sb-state`
  when mokutil is installed, otherwise from the `SecureBoot` EFI variable; an
  EFI machine whose state cannot be read is refused the same way, and a legacy
  BIOS boot (no `/sys/firmware/efi`) has no Secure Boot;
- asks for the licence first: on an interactive run it shows the licence URL
  and asks y/N; on a non-interactive run it proceeds only with
  `TAOS_ACCEPT_NVIDIA_LICENCE=1` (`TAOS_LICENCE_ACCEPTED_BY` records an owner
  who accepted elsewhere). Without acceptance nothing on the host changes;
- enables the `contrib non-free non-free-firmware` apt components (the
  proprietary driver lives in non-free), editing the deb822 or classic sources
  file as root, idempotently, keeping a `.bak`, then runs `apt-get update`.
  Each component is matched as a whole word, so the Debian installer default
  `main non-free-firmware` still gains `non-free`;
- records the acceptance (who, licence + driver version, when) as one JSON
  line in `/var/lib/tinyagentos-worker/licences.jsonl`, written as root; if the
  record cannot be written the driver is not installed;
- installs `linux-headers-$(uname -r) nvidia-driver firmware-misc-nonfree` and,
  on failure, warns with the apt output tail and continues (the worker still
  installs on CPU);
- reboots only when allowed: `TAOS_ALLOW_REBOOT=1`, or an interactive yes. The
  reboot runs at the very end of the install, after the service unit is in
  place, so the worker service (enabled, restarts at boot) re-probes the GPU on
  the next start. No resume unit is needed.

Other distros (and a Debian host where the module is already loaded) keep the
printed advice. The licence-acceptance records are forwarded to the controller's
`LicenseAcceptancesStore` by a follow-up card, not here.

### Finding the controller (mDNS discovery)

The controller advertises itself on the LAN as `_tinyagentos._tcp.local.`
(URL, hub identity fingerprint, and hardware tier in TXT records), so the
pairing CLI can find it instead of asking for a typed URL:

```bash
# Scan, pick from the list, pair:
python -m tinyagentos.worker.pair --name gpu-box-01 --register-after

# Pair only with one specific controller, no prompt:
python -m tinyagentos.worker.pair --expect-fingerprint <sha256-hex> --register-after

# Just scan (one line per controller); --pick prints the chosen URL and
# its fingerprint (one per line) for scripts:
python -m tinyagentos.worker.discovery
python -m tinyagentos.worker.discovery --pick
```

The pick list shows each controller's fingerprint in short form (the
first 8 hex characters) next to its URL, so you can compare it with
what the controller's Cluster page shows.

mDNS itself is unauthenticated, so the advertised fingerprint is
verified, not just displayed: before pairing, the pair CLI challenges
the controller at the chosen URL to prove possession of the hub key
behind the advertised fingerprint (a signature over a random nonce,
checked against that fingerprint). A controller that cannot prove it
-- a LAN impostor that merely copied the TXT record -- is refused
before any pairing state is created. The pairing code and the
controller-side admin approval are still required afterwards, exactly
as with a hand-typed URL.

The proof has a limit worth knowing: it authenticates the proof
exchange only. The pairing requests that follow are not bound to the
verified key, so an impostor that *relays* the challenge to the real
controller (and relays the pairing traffic too) can pass the proof.
What still gates that relay is the pairing code and the
controller-side admin approval: the worker's signing key is only
released after a human approves the pairing in the real controller's
UI. Binding the pairing exchange itself to the verified hub key is a
tracked follow-up.

The `tier` TXT record reveals the controller's hardware profile to
anyone on the LAN. It is advertised by default; set
`mdns.advertise_tier: false` in the controller's config to leave it
out. The URL and fingerprint records are always advertised.

When nothing is discovered the pair CLI falls back to asking for the URL
by hand. Discovery is LAN-only; remote attach still uses pairing codes.

### Sign-in on this machine (pair once, signed in everywhere)

On a desktop or phone that runs only the worker (no local controller), the
node sign-in service signs the person logged in here in to the hub with no
username or password. It serves the desktop sign-in socket
(`/run/taos-sso/desktop-sso.sock`) that the native apps already ask, reads the
caller's uid from the kernel, and signs the request with this worker's
pairing key:

```bash
python -m tinyagentos.worker.node_signin http://<hub>:6969 --name <worker name> --state-dir <worker state dir>
```

As a system service: `systemd/taos-node-signin.service`, configured by
`/etc/taos/node-signin.env` (`TAOS_WORKER_PYTHON`, `TAOS_CONTROLLER_URL`,
`TAOS_WORKER_NAME`, `TAOS_WORKER_STATE_DIR`). It refuses to start over a
socket another process (a local controller) is serving.

The first time a person signs in to this machine, the hub owner gets one
Decision ("Sign in <account> on <worker> as you?"). Approving it links the
account and turns on sign-in from this machine for the owner; revoking the
worker on the hub ends its sessions. Only accounts with uid 1000 to 59999 and a
login shell are ever forwarded.

## What it does

1. **Detects hardware** — CPU, GPU, NPU, RAM via `tinyagentos.hardware`
2. **Discovers backends**: probes standard ports for Ollama (11434), rkllama (7833; 8080 legacy), llama.cpp (8080), vLLM (8000)
3. **Registers** with the controller via `POST /api/cluster/workers`
4. **Heartbeats** every 5 seconds via `POST /api/cluster/heartbeat` with CPU load
5. **Self-updates** — installs a new version, restart, health-checks, and rolls back on failure (see below)
6. **Picks up queued benchmark runs**: a manual "Re-run benchmarks" click is
   queued on the controller and delivered in the heartbeat response, because
   the agent polls and has no inbound HTTP surface. The agent then runs
   `python -m tinyagentos.benchmark.runner` as a subprocess (one run at a time,
   at most three attempts per request), and posting the results clears the
   queue entry. See `tinyagentos/worker/benchmark_pull.py`.
7. **Keeps the worker link open** when the controller offers it (its register
   reply carries `"worker_link": true`): one outbound websocket to
   `/api/cluster/workers/<name>/link`, through which the controller reaches
   this worker's engines and services as `taos-worker://<name>/<service-id>/...`.
   Nothing listens on this device for it, so it works behind NAT and with or
   without a tailnet. See "Worker link" below.

## Worker link

`tinyagentos/worker/link.py` (session and reconnect), `link_streams.py`
(request streams), `link_pin.py` (controller pin), `link_ws.py` (the socket).
Requests for a service on this machine pass `service_gate.py`: `service_manifest.py`
reads the service files, `service_kinds.py` lists what each kind of service may be
asked, and `service_drain.py` keeps the route of a removed service until the work
already begun on it has ended.

- The upgrade is signed with the pairing key (`GET` over the link path and a
  one-time `X-TAOS-Nonce`); the controller refuses a replayed nonce, a name
  that differs from the path, or a bad signature with 401.
- Inside the socket the worker sends `hello{nonce}` and the controller must
  answer with its hub identity proof over a nonce derived from the pairing key
  and both nonces of this link, so a server without the pairing key cannot
  borrow a proof from the real controller's public identity-proof endpoint. The proof's key must
  match the fingerprint pinned in `<state dir>/controller_fingerprint` (0600),
  written at pairing. A worker paired before the link existed pins on its
  first verified link once and logs `pinned controller fingerprint ...`;
  afterwards a different controller is refused, with both fingerprints in the
  log. Re-pair the worker to trust a different controller. The worker then
  answers the controller's fresh challenge with a pairing-key MAC in
  `ready`, so a replayed upgrade never gets a link. Nothing is served before
  both checks pass.
- Reconnects use backoff 1, 2, 4 ... 30 s plus up to 1 s of jitter; pings
  every 10 s keep NAT mappings open. The backoff resets only after a link has
  stayed up for 30 s, so a controller that accepts and then drops the link is
  not redialled every second. A pin file that does not hold a fingerprint
  refuses every controller (logged) until it is fixed or the worker re-pairs.
  The heartbeat loop never waits on the link.
- Requests are answered by a pluggable handler. Until the service gate lands
  every service answers 404.

## Self-update (taOS #890 C3)

The worker can update itself without manual SSH. The controller's update plan
starts it (`docs/agent-coordination.md`, "Update everything"); a local trigger
file is a second entry point (see "Local trigger" after the flow). Either way
the worker executes the same lifecycle:

1. **Order**: the worker opens no port, so the order comes in the answer to its
   heartbeat: `update_request` `{id, commit, branch, timestamp, signature}`
   (`update_requests.py`), signed with this worker's own key. An order that is
   unsigned, meant for another worker, too old or already ended is refused. It
   is kept in `update-request.json` in the state dir and carried out once; one
   that was kept but not started before a stop is started after it. When its
   end cannot be written (full disk), the claimed trigger is renamed to
   `update-trigger.ended.json`, so that a restart does not run it again. The
   worker installs exactly that commit and refuses one that is older than
   what it has. Every heartbeat says which commit runs and how the last order
   ended, so a lost report is not lost for good.
2. **Restart** — the worker restarts itself after install.
3. **Health-check** — post-restart, the worker runs its health-check hook
   (`tinyagentos.worker.self_update.post_update_startup`) as a fire-and-forget
   task so the heartbeat loop is never blocked by the grace period.
   The helper's health-check verifies the worker service is active and
   that its main process is the worker entrypoint and has stayed up —
   the worker opens no listening port, so there is no port to probe.
   It also requires proof the worker is reaching the controller: after
   every successful heartbeat the worker rewrites a `last-heartbeat-ok`
   timestamp in its state dir (and clears it when its run loop starts),
   and the check fails when that timestamp is missing or older than
   `TAOS_HEALTH_HEARTBEAT_MAX_AGE_S` seconds (default 60; the heartbeat
   interval is 5s).  On macOS, a launchd entry with no PID (`-`) fails
   the check — loaded is not running.
4. **Outcome** — the worker reports `success`/`rollback` to
   `POST /api/cluster/workers/{name}/update-outcome` (HMAC-authenticated);
   on failure it rolls back to the previous version automatically.
5. **Drain** — the heartbeat response carries `drain_complete`; the worker
   waits for in-flight leases to release before proceeding, instead of
   waiting out the full timeout.

### Local trigger

An operator or cron job on the worker host can start the same update
without the controller:

```bash
sudo taos-deploy-helper.sh trigger-update <target_ref> [--no-graceful]
```

This atomically writes `update-trigger.json` (`target_ref`, `graceful`)
into the worker's state dir (`$TAOS_WORKER_STATE_DIR`); the worker's
heartbeat loop claims it and runs the full lifecycle. It is the only
writer of that file besides the order above.

The installed helper knows the worker's folder (`WORKER_DIR`, written in by
`install-worker.sh`). `checkpoint`, `rollback`, `update-worker` and
`trigger-update` do their work in that folder as its owner; root only restarts
the service. macOS and in-place workers have no helper: an order ends as failed.

`storage_backup_marker.py` reads the installer's note about a kept storage pool.

Rollback is deliberately narrow: `taos-deploy-helper.sh rollback <tag>`
only accepts the helper's own pre-update checkpoint tags
(`taos-worker-pre-update-*`).

Per-worker deploy locks prevent concurrent install/restart calls on the same
worker from double-installing.

## Extra backends (`TAOS_EXTRA_BACKENDS`)

Probe backends beyond the default ports with comma-separated `type=url` pairs, e.g. `TAOS_EXTRA_BACKENDS="ollama=http://192.168.1.20:11434,llama-cpp=http://127.0.0.1:9000"`. At most 16 entries are used.

- `type`: a local backend the worker can probe: `rkllama`, `ollama`, `hailo-ollama`, `llama-cpp`, `llama-swap`, `vllm`, `exo`, `mlx`, `sd-cpp`.
- `url`: a base URL whose host is `localhost` or a literal loopback or private-LAN IP (127/8, 10/8, 172.16/12, 192.168/16, ::1, fc00::/7). Hostnames are not resolved, and link-local and cloud-metadata addresses are refused.
- Invalid entries are skipped with one warning in the worker log. An entry that repeats a default (same type and port; `localhost`, `127.0.0.1` and `::1` count as the same host) is probed once.
- Each candidate gets 10 s in total, so a slow or stalled server cannot hold up the heartbeat. A LAN entry is never advertised as the worker's own URL: without `advertise_url` or `TAOS_ADVERTISE_IP` the worker uses its first live local backend, else its own LAN address.

The worker manifest is probed too: for each entry, the origin of its `health_url` (loopback only, on the declared `port` if one is set; the path is not used), else, or if that is rejected, `http://localhost:<port>`. Declared software that is running is reported live. Software that is not running appears as `stopped`, one entry per declared port.

### llama-swap

[llama-swap](https://github.com/mostlygeek/llama-swap) has no default probe (its default port 8080 is also llama.cpp's and rkllama's legacy port), so configure it: `TAOS_EXTRA_BACKENDS="llama-swap=http://127.0.0.1:8080"`. The worker reads `models` from `GET /v1/models` (local models only; peer models run elsewhere) and `loaded_models` from `GET /running` (`{"running": [{"model", "state", ...}]}`; `starting` and `ready` count as loaded). A server without `/running` is not llama-swap and is left to the other types; a llama-swap server on a `llama-cpp`/`vllm` default port is reported once, as `llama-swap`. llama-swap's API key (`apiKeys`) is not supported yet.

Unloading a model is left to the GPU work queue (#3230): `tinyagentos/backend_unload.py` calls `POST /api/models/unload/<model>`, never llama-swap's unload-all.

## Standalone binaries

Build a single-file executable with PyInstaller:

```bash
bash scripts/build-worker.sh
```

The output goes to `dist/tinyagentos-worker-linux` (or platform equivalent). Distribute this file — no Python installation required on the target machine.

## Platform notes

### macOS

- The tray app hides itself from the Dock automatically (LSBackgroundOnly)
- Requires `pyobjc-framework-Cocoa` if you want guaranteed Dock hiding; falls back gracefully without it
- Build with py2app for a native `.app` bundle

### Windows

- Works with the default Windows notification area
- To run at startup, add a shortcut to `shell:startup` or use Task Scheduler
- Build with `pyinstaller --noconsole` for a windowless executable

### Linux

- Requires a system tray (most desktop environments have one)
- On GNOME, install the AppIndicator extension
- For autostart, add a `.desktop` file to `~/.config/autostart/`
- Headless mode works on any Linux system including servers and SBCs

### Android (Termux)

Android phones can join the cluster as compute workers via Termux. The setup
script installs llama.cpp, builds it from source, and creates a standalone
worker script:

```bash
# In Termux:
curl -sL https://raw.githubusercontent.com/jaylfc/taOS/master/tinyagentos/worker/android_setup.sh | bash

# Download a small model:
wget -O ~/model.gguf https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/main/qwen3-1.7b-q4_k_m.gguf

# Start the worker:
python ~/tinyagentos-worker.py http://YOUR-SERVER:6969 --model ~/model.gguf
```

The worker registers with platform `android` and runs llama.cpp in CPU mode.
See `android_setup.sh` for the full setup script.

### iOS

iOS does not support background inference servers. See `ios_guide.md` for
options including using LLM apps with Shortcuts automation and using an
iPad/iPhone as a dashboard client via the PWA web interface.
