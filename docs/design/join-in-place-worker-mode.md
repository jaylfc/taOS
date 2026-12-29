# Join-in-place worker mode (design spec)

Status: DRAFT for lead + Jay review. Prerequisite for the taosdesktop-to-Pi
migration (Order step 1). Author: taOS-quickfix.

Card: queue item 2 (lead msg 10113), prerequisite for the taosdesktop-to-Pi
migration (inbox/taosdesktop-agents-to-pi-20261209.md, Target + Order step 1).
Goal: a machine that already runs engines (taosdesktop: strata-engine on the
3090, the reviewer on the 3060, image generation) joins a controller (the Pi)
as a worker WITHOUT the privileged worker LXC, and lets the controller manage
this machine's incus containers as a remote with a pinned certificate.

Base: fresh origin/dev (b4791b9b8). The whole pairing / worker / incus-enroll
stack already lives on dev (worker/pairing.py, worker/pair.py, worker/enroll.py,
worker/agent.py, routes/cluster.py manual-claim + workers + incus-enroll,
routes/cluster_migrate.py remotes, containers.remote_add). This card adds the
host-side join-in-place service on top of it; it does not fork the pairing flow.

## What runs where

Joining machine (taosdesktop), one small host daemon `taos-join` (systemd
service, runs as a normal user, no root, no LXC):

1. Pair (outbound). First run shows this machine's LAN address + a pairing PIN
   and polls the controller's manual-claim endpoint until the controller owner
   approves. On approval it collects a 32-byte signing key and stores it 0600 in
   the worker state dir. This is the existing manual-PIN pairing (the same flow
   the #4794 first-run join drives), reused as-is via
   `worker.pairing.run_manual_pairing`.
2. Advertise engines (outbound). After pairing the daemon runs the existing
   `WorkerAgent` loop: signed `POST /api/cluster/workers` registration, then a
   heartbeat every few seconds. The engines already running on the host are
   discovered by `WorkerAgent.detect_backends` (see below) and ride in the
   registration + every heartbeat, so the controller's cluster view shows what
   this machine actually runs, live.
3. Incus remote trust (the safe-range port + pinned certificate). The daemon
   brings up the machine's incus daemon HTTPS listener on a safe-range port,
   generates a one-time trust token, and POSTs the signed
   `/api/cluster/workers/{name}/incus-enroll` with that URL + token. The
   controller runs `incus remote add <name> <url> --token <token>
   --accept-certificate`, which pins this machine's incus certificate. From then
   on the controller can create / start / stop / migrate this machine's incus
   containers over that remote (service_migrator.migrate_service already targets
   a registered remote).

Controller (the Pi): unchanged. It already serves manual-claim, the signed
workers register/heartbeat, the HMAC-gated incus-enroll, and the incus remote
add. This card adds no controller route.

## Ports

Every host port comes from the taOS safe range 30000-32767 (Jay's rule;
routes/first_run.py SAFE_PORT_MIN/MAX). Two ports are involved:

- The incus daemon HTTPS endpoint that the controller pins, configured to a
  safe-range port (default 30900, configurable) on ONE address: the local
  address the controller reaches this machine on (resolved from the route to
  the controller host, or `--incus-address` explicitly), never a wildcard.
  This is the "safe-range port" the inbox doc means: "the Pi adds taosdesktop
  as an incus remote over a safe-range port with a pinned certificate." The
  incus default (:8443) is a popular port and is not used. Fix round (msg
  10116, security): an earlier draft bound the wildcard `:<port>`, exposing
  the listener on every interface (LAN, Tailscale, any bridge); the set value
  is now `<that-ip>:<port>` and wildcard addresses are refused. A non-empty
  `core.https_address` already pointing elsewhere is NOT clobbered (an
  existing listener may serve other clients): the join refuses with the
  current value named unless `--replace-incus-listener` is passed.
- The daemon itself binds NO separate HTTP listener. Pairing, engine
  advertisement and enrollment are all outbound to the controller; the only
  inbound surface is the pinned incus endpoint above. This keeps the attack
  surface at one cert-pinned listener instead of two.

Disclosed design choice: msg 10113 says "a small host service on a safe-range
port". I read the safe-range port as the incus endpoint the service brings up
and enrolls (matching the inbox doc), not a second listener the daemon binds.
If the lead wants the daemon itself to be reachable (a minimal health/status
listener on a safe-range port), that is a small add-on; say the word and I will
add it. I did not build it unasked to avoid a second inbound surface.

## Auth

- Pairing: manual PIN. The controller owner types the machine's address + PIN
  into taOS > Cluster > Add worker (admin session); the machine polls
  manual-claim with name + code. A wrong code is indistinguishable from waiting
  (both 202), so the PIN cannot be probed. The claimed signing key is per-worker
  and stored 0600.
- Registration / heartbeat / enroll: HMAC-SHA256 over
  `<ts>.<METHOD>.<path>.<sha256(body)>` with the signing key (worker_auth).
  The body name must equal the header worker name, so a paired worker cannot act
  as another. 409 on register (already registered) counts as success.
- Incus remote: a one-time trust token generated on the joining machine
  (`incus config trust add`), handed to the controller once via the signed
  enroll call. The controller's `incus remote add --accept-certificate` pins the
  machine's certificate; later calls are certificate-authenticated, not token.
  The enroll endpoint is HMAC-gated and host-matched (the incus_url host must
  equal the registered worker address), so a paired worker cannot enroll an
  arbitrary remote.
- Controller-to-machine container management: over the pinned incus certificate,
  not over the worker HTTP API. No new controller-to-worker HTTP route is added.

## How engines are discovered

`WorkerAgent.detect_backends` probes, live, three sources and reports only what
answers:

1. Default candidates (ollama, llama-cpp, vllm, exo, mlx, lmstudio, whisper,
   kokoro, moss, rkllama, hailo-ollama, sd-cpp) on their standard loopback ports.
2. `TAOS_EXTRA_BACKENDS="type=url,..."` for engines on non-default ports. URLs
   must be loopback or private-LAN (no hostnames, no link-local/cloud-metadata);
   at most 16 entries. This is how taosdesktop's non-standard engines are
   declared: strata-engine, review-3060 and the image-generation server each get
   a `type=url` entry pointing at their safe-range loopback port.
3. The worker manifest `/etc/taos/worker-models.json` (models the machine CAN
   run, with health URLs), probed the same way.

Each live backend carries its loaded model list, so the heartbeat reports what
is actually loaded now, not a static declaration. A declared-but-stopped engine
shows as `stopped` rather than vanishing. For taosdesktop the card's three
engines map onto probeable types (strata/reviewer as their server type, image
generation as sd-cpp); the exact `type=url` entries are operator config for the
live rollout, not hardcoded here.

## Incus remote trust setup (the trust chain)

One implementation, `tinyagentos/worker/incus_enroll_root.py`, in this order.
Every write is skipped when the host already matches, so a second run changes
nothing.

1. Read the worker's signing key. Not paired: stop.
2. Create the incus project (default `taos`) restricted, or bring a project
   taOS created back to those settings. A project of that name with instances
   that taOS did not create is refused. If this fails, nothing is sent.
3. Put `core.https_address` on one address and a port from 30000-32767, record
   the port in `/etc/taos/ports.tsv`.
4. Signed `POST /api/cluster/workers/{name}/incus-enroll` with
   `check_only: true`: is there already a remote that sees only this project?
5. Remove any trust entry for this controller that is not limited to exactly
   that project. While one exists, incus keeps trusting the certificate without
   limits and ignores a new token.
6. `incus config trust add taos-controller-enroll --restricted --projects
   <project>`, then the signed POST with the token. The token is held in memory
   only, and revoked afterwards.
7. Controller (`containers/remote_scoped.py`): `incus remote add ... --project
   <project>` with the token on stdin, then `incus project list <name>:` must
   show that project alone, or the remote is removed and the request fails.

Project settings and why: `features.profiles=false` so containers use the host's
default profile and its pool (a restricted key can only read it);
`features.images` and `features.storage.volumes` are true so the key cannot
write to or attach another project's objects; `restricted.devices.proxy=block`
because a proxy device connects from the host side as root and could reach the
incus admin socket; `restricted.devices.disk=managed` (no host paths);
`restricted.networks.access` set to the default profile's networks because
without it a restricted key can create new bridges in the default project.

Limits: the key can still read the default project's profiles and networks, and
containers it creates are on the host's managed network. Behaviour was checked
against the incus source, not against a running daemon.

Workers in the default `lxc` mode still enrol the incus nested in their worker
LXC without a project; that path is unchanged here.

## Installer path (tsk-4dfk6e)

`scripts/install-worker.sh` with `TAOS_WORKER_MODE=in-place` (Linux) installs
this daemon on a host as a dedicated `taos` system user, the shape already
running by hand on the reference host: install dir `/opt/tinyagentos`, state
dir `/var/lib/taos-cluster-worker/state`.

- No worker LXC, storage pool, `incus admin init|storage|launch`, nftables rule
  or bundled Ollama. If incus already has a pool the installer logs
  `incus already initialised: leaving existing pools and containers alone`.
- `taos` has no password and `/usr/sbin/nologin`, and is NOT added to
  `incus-admin` (that group is root in practice) nor given
  `SupplementaryGroups=`. The in-place installer writes no deploy helper and
  no sudoers line, so installing engines remotely is not available on this
  path until the narrow root helper (fixed, logged action list) lands.
- Pairing runs in the foreground (`--pair-only`, as `taos`) so the PIN prints
  on the installer's terminal; the service then starts with a key in place.
- The unit always runs `... --headless --join-in-place --no-incus-enroll`.
  Enrolment is one root step of the installer, `TAOS_INCUS_ENROLL=1`, run after
  the service is active. The installer copies the single enrolment file into a
  root-owned directory, checks its pinned sha256 and runs it with the system
  `python3 -I`, so nothing `taos` can write runs as root. Re-running it enrols a
  worker that joined earlier without a new pairing. Enrolment without a person
  needs the root helper (tsk-yqnv6q).
- `TAOS_INCUS_PORT` must be 30000-32767 and is recorded once in
  `/etc/taos/ports.tsv`.

## Rollback

- A worker joined by the installer (`TAOS_WORKER_MODE=in-place`): run
  `sudo systemctl disable --now tinyagentos-worker`; keep
  `/etc/systemd/system/tinyagentos-worker.service` disabled for seven days
  (the retired-service rule below), then remove it. A manually configured
  `taos-join` service: stop and disable it. Either way the engines keep running
  standalone exactly as before. What the install left stays until removed by
  hand: the `taos` system user, the checkout in the install dir (owned by
  `taos`), the state dir with the signing key, and the `/etc/taos/ports.tsv`
  line. The installer never touches an install dir another service uses.
- Enrolment: `incus config trust remove <fingerprint>` for
  `taos-controller-enroll`, unset `core.https_address` if nothing else uses it,
  remove the port's line from `/etc/taos/ports.tsv`, and `incus project delete
  <project>` (the `TAOS_INCUS_PROJECT` used, default `taos`) once it is empty.
- Controller side: remove the remote (`DELETE /api/cluster/remotes/<name>` or
  `incus remote remove`) and unregister the worker
  (`DELETE /api/cluster/workers/<name>`, which revokes the signing key and ends
  its sessions).
- The signing key and any state live under the worker state dir; removing the
  service leaves them in place but unused. No data is destroyed on rollback.
- Per the migration plan's standing rule, a retired service stays disabled (not
  deleted) for 7 days.

## Scope of this card

Ships: the host-side join-in-place daemon (pair + advertise + enroll), RED-first
tests for pairing, engine advertisement and remote registration, the worker
README section, and a changelog fragment. Does NOT ship: any live change to the
Pi or taosdesktop (the card forbids it), any controller route, the agent
containers themselves (later migration steps), or a dedicated status listener
(offer above). The live `type=url` engine config and the incus port config are
operator steps for the rollout, documented here, not executed by this card.