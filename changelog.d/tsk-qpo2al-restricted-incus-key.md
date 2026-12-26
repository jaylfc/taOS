### Security
- A worker joined in place now gives the controller an incus key limited to one incus project (default `taos`) instead of full admin over every container on that machine. The project is restricted: unprivileged containers only, no nesting or low-level config, no host paths, no raw host devices, no proxy devices (a proxy device can reach the host's incus admin socket), and only the networks the host's default profile already uses. A project that cannot be set up refuses enrolment before anything is sent. The controller accepts the remote only if its key sees that project alone, and it hands the one-time token to incus on stdin, not on the command line.
- The `taos` service user still has no incus rights and is never added to `incus-admin`.

### Added
- Installer: `TAOS_INCUS_ENROLL=1` (with `TAOS_WORKER_MODE=in-place`) enrols the machine as one root step after the worker service is up. To enrol a worker that joined earlier, run the installer again with the same settings and this variable: no new pairing, containers in other projects are not listed or changed, and a second run changes nothing. `TAOS_INCUS_PROJECT` picks the project; `TAOS_INCUS_REPLACE_LISTENER=1` replaces an existing `core.https_address`; `TAOS_INCUS_PORT` (30000-32767, default 30900) is recorded in `/etc/taos/ports.tsv`.
- Cluster app, worker detail (desktop and phone): one line, "taOS can run agents here" or the reason why not. Today every remote agent is refused because the network LLM gateway is not built, so an enrolled worker shows that reason.
- Agent and CLI path for the same answer: `GET /api/cluster/workers/{name}/agent-access` and `taosctl cluster agent-access <name>`.
- `python -m tinyagentos.worker <controller> --join-in-place --incus-project <name>`.

### Changed
- The worker service always runs with `--no-incus-enroll`; `TAOS_INCUS_ENROLL=1` no longer removes that flag.
- `GET /api/cluster/workers/{name}/instances` shows only the instances of the taOS project on a project-limited worker.

### Upgrade notes
- Update the controller first: an older controller cannot confirm a limited key and the installer refuses without creating a token.
- An earlier unrestricted trust entry for this controller is removed by the enrolment step and replaced by the limited one.
- Containers in the `default` project are not reachable with the limited key. Moving them into the taOS project is separate work.
- App installs on a project-limited worker that need a proxy device or a host path mount are refused by incus.
- To roll back: on the controller `incus remote remove <worker>`; on the worker `incus config trust list`, then `incus config trust remove <fingerprint>` for `taos-controller-enroll`, `incus config unset core.https_address` if nothing else uses it, delete the port's line from `/etc/taos/ports.tsv`, and `incus project delete <project>` (the `TAOS_INCUS_PROJECT` used, default `taos`) once it is empty. The old unrestricted access is not restored by any taOS step.

### Known limitations
- Not yet run against a real incus daemon or worker.
