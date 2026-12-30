# Runbook: Agent Archive, Restore, and Purge

**Audience:** taOS admins and power users operating via the local API.
**Auth:** all examples use the local token. Adapt if you have a browser session.

---

## Quick reference

| Operation | HTTP call | One-liner |
|---|---|---|
| Archive | `DELETE /api/agents/{slug}` | `curl -s -X DELETE http://127.0.0.1:6969/api/agents/<slug> -H "Authorization: Bearer $(cat data/.auth_local_token)"` |
| Restore | `POST /api/agents/archived/{id}/restore` | `curl -s -X POST http://127.0.0.1:6969/api/agents/archived/<id>/restore -H "Authorization: Bearer $(cat data/.auth_local_token)"` |
| Purge | `DELETE /api/agents/archived/{id}` | `curl -s -X DELETE http://127.0.0.1:6969/api/agents/archived/<id> -H "Authorization: Bearer $(cat data/.auth_local_token)"` |

---

## When to use this

- **Archive a misbehaving agent** — stop it cleanly and preserve history for
  post-mortem, without hard-deleting anything.
- **Free resources without losing history** — archive stops the container and
  frees RAM/CPU. The workspace, memory, and trace data are all preserved.
- **Roll back a bad deploy** — archive the broken agent and restore from an
  earlier snapshot.

---

## Archive flow

`DELETE /api/agents/{slug}` archives instead of hard-deleting. In the UI this is
Remove.

What happens, in this order:

1. taOS asks incus for the agent's container (`taos-agent-{slug}`, the legacy
   `taos-{slug}`, or the same two forms of the display name), across all
   projects. A container that belongs to another agent is never picked. If incus
   does not answer, the call returns `503` and nothing is changed.
2. The container is force-stopped and its state is read again. It must be
   `Stopped`.
3. A named incus snapshot is created:
   `incus snapshot create taos-agent-{slug} taos-archive-<YYYYMMDDTHHMMSS>` (UTC).
   If the container's project refuses snapshots, the stopped container itself is
   the archive (a **kept container**, see below). No project setting is changed.
4. Chat history is exported to
   `{data_dir}/archive/{slug}-<ts>/chat/chat-export.jsonl` on the host.
   This copy is host-owned: it survives the removal of the container, and is
   deleted when the archive is purged.
5. The agent's credentials and memory shelf grants are revoked.
6. The config entry moves from `agents` to `archived_agents`.
7. The DM channel is flagged archived in the chat store.

The container remains in place and is left stopped.

```bash
curl -s -X DELETE http://127.0.0.1:6969/api/agents/<slug> \
  -H "Authorization: Bearer $(cat data/.auth_local_token)"
```

Expected response on success:

```json
{
  "status": "archived",
  "name": "my-agent",
  "id": "a1b2c3d4e5f6",
  "archived_at": "20260416T143022",
  "snapshot_name": "taos-archive-20260416T143022",
  "export_path": null
}
```

An agent that never had a container is deleted, or, when it has chat or trace
history, archived without a snapshot.

### Kept containers

Some installs do not let taOS take snapshots. There the response has
`"snapshot_name": null` and `"kept_container": true`, and the archived entry
records `kept_container`, `autostart_before` and `archived_by`. The container
carries these instance settings until it is restored or purged:

| Setting | Value |
|---|---|
| `user.taos.archived-at` | UTC time of the removal |
| `user.taos.archived-by` | user id (`local` for the host token) |
| `user.taos.archive-id` | the archive entry's `id` |
| `boot.autostart` | `false`, so it stays off after a restart of the machine |

Do not start, change or delete a kept container by hand: it is the only copy of
the agent's files. It is not exported for `archive.target`.

### When Remove fails

- Before the credentials are revoked, the change is undone: the marks are taken
  off, `boot.autostart` goes back, and a container that was running is started
  again. A paused agent is left stopped and the error says so. If the start
  fails, the error says that too.
- From the first revoke until the settings are saved, the agent is not started.
  It stays listed with status `failed` and the reason "Removing did not finish.
  Try Remove again." Run Remove again; it can be repeated until it succeeds. A
  container that was already marked as kept stays a kept container. If
  the settings file cannot be written, that state is only held in memory until
  the service restarts.

**Trace data is not included in the snapshot.** Traces live in
`{data_dir}/trace/{slug}/` on the host, bind-mounted to `/root/.taos/trace/`
at run time. They remain on the host after archive and are accessible to the
trace API without entering the container. Pre-archive trace history is fully
preserved.

### The name stays taken

While an archive has a container (kept or snapshot), the internal name stays
taken. A new agent with the same typed name gets the next free internal name
(`my-agent-2`) and keeps the typed name as its display name. A JSON import with
that name is refused with `409`. Purge frees the name.

---

## archive.target options

The `archive.target` key in `data/config.yaml` controls where the snapshot
lives. Default is `pool:`, which keeps the snapshot on the same incus storage
pool as the container. Three forms are accepted:

| Value | Behaviour |
|---|---|
| `pool:` (default) | Snapshot stays on the local storage pool. Zero-copy on btrfs/ZFS. Fastest restore. |
| `path:/abs/path` | After snapshot creation, export a tarball to the given absolute path on the host. Chat export and config entry are still written. Useful for off-pool long-term storage. |
| `s3://bucket` | Logged and skipped today. The snapshot is created on the pool; the S3 export step is a no-op with a warning in the taOS log. Planned for a future release. |

Example override in `data/config.yaml`:

```yaml
archive:
  target: path:/mnt/backup/taos-archives
```

With `path:`, the tarball lands at `/mnt/backup/taos-archives/{slug}-<ts>.tar.gz`.
The in-pool snapshot remains until the agent is purged.

---

## Listing archives

```bash
curl -s http://127.0.0.1:6969/api/agents/archived \
  -H "Authorization: Bearer $(cat data/.auth_local_token)" | jq
```

Each entry contains `id`, `archived_at`, `archived_slug`, `snapshot_name`,
`archived_by` (entries made by this version), an `original` snapshot of the agent
config at archive time, and for a kept container `kept_container: true` and
`autostart_before`.

---

## Restore flow

```bash
curl -s -X POST \
  http://127.0.0.1:6969/api/agents/archived/<archive_id>/restore \
  -H "Authorization: Bearer $(cat data/.auth_local_token)"
```

Expected response on success:

```json
{
  "status": "restored",
  "id": "a1b2c3d4e5f6",
  "name": "my-agent",
  "display_name": "My Agent",
  "new_llm_key": true
}
```

**What restore does:**

1. Resolves the name. It is normally the old one. If a live agent already has it
   (possible only for names handed out by an earlier version), the restored
   agent gets `my-agent-2` and the container is renamed. The name it has
   (`container_name`) and the name it gets (`restore_name`) are saved in the
   entry first. A failed rename stops the restore.
2. Snapshot archive: restores the snapshot
   (`incus snapshot restore taos-agent-{slug} taos-archive-<ts>`).
   Kept container: no snapshot call. The container must exist, be `Stopped` and
   carry this entry's `user.taos.archive-id`, otherwise the answer is `409`
   (`503` if incus does not answer) and the entry stays.
3. Writes a new local token and a new gateway key for the agent (the old ones
   were revoked).
4. Moves the entry back to `config.agents` and saves the settings. The agent
   carries `restore_unfinished` until everything below is done; when the service stops
   before that, its next start does steps 5 to 7.
5. Kept container: removes the three `user.taos.*` marks and puts
   `boot.autostart` back. If that fails, the agent is restored all the same and
   the answer has a `warning`: it may stay off after a restart of the machine.
   taOS does this step again at its next start.
6. Starts the container, puts the new token and model key into the systemd
   units in `/etc/systemd/system`, the environment files they name and the
   settings of Hermes and Nanobot, restarts those services and lists the agent
   as `running`. An agent that was `failed` when it was removed comes back as
   `failed` and is not started.
   If the container does not start or its services do not get the credentials,
   the agent stays `stopped` and the answer has a `warning`; Start tries again.
7. Re-imports the chat export if there is one, and unflags the DM channel. If
   the chat store fails, `restore_unfinished` stays and the next start of taOS
   does this step again.

Any failure before the entry has left the archive keeps the entry, puts the
container name back and revokes the new credentials, so Restore can be run
again. The same holds when the service stops in the middle: until the settings
are saved the container keeps its marks, and it is also found under the new name.

---

## Purge flow

Purge is permanent. There is no undo. Purge and Restore take turns: a Purge
sent while a Restore runs waits for it, and answers `404` when the agent is back.

```bash
curl -s -X DELETE \
  http://127.0.0.1:6969/api/agents/archived/<archive_id> \
  -H "Authorization: Bearer $(cat data/.auth_local_token)"
```

Expected response:

```json
{"status": "purged", "id": "a1b2c3d4e5f6"}
```

**What purge destroys:**

- The container and all its snapshots via `incus delete --force taos-agent-{slug}`.
  For a kept container this is the only copy of the agent's files. An archive
  that never had a container deletes no container.
- The archive directory `data/archive/{slug}-<ts>/` and its contents (chat
  export), and the exported tarball if one was recorded.
- DM channel and its message history.
- The `archived_agents` config entry. The name is free again.

**What purge does not destroy:**

- Trace data at `{data_dir}/trace/{slug}/`. Traces are host-owned and not
  part of the container snapshot. They remain on disk after purge for forensic
  use and must be removed manually if needed.

---

## Legacy archived agents (pre-Phase-2 format)

Agents archived before Phase 2.B was deployed have no `snapshot_name` field
in their `archived_agents` config entry, and an `archive_container` field instead.
Attempting to restore them returns:

```
HTTP 500: "Archive entry has no snapshot_name — created with legacy archive path"
```

This is a one-time concern — all newly archived agents use the snapshot path.
For existing legacy entries, two options:

**Option A — purge.** If the agent's state is no longer needed:

```bash
curl -s -X DELETE \
  http://127.0.0.1:6969/api/agents/archived/<archive_id> \
  -H "Authorization: Bearer $(cat data/.auth_local_token)"
```

Legacy purge still works: it destroys the old renamed container
(`taos-archived-{slug}-{ts}`) and removes whatever archive directories exist.

**Option B — manual re-snapshot.** If you want to migrate the agent to the
snapshot format, contact the development team for a one-off migration procedure.
The general approach is to re-attach the legacy `agent-home/`, `agent-workspaces/`,
and `agent-memory/` directories as bind mounts on the renamed container, start
it, take a new snapshot, archive under the new format, and clean up. This is
not scripted because the volume of legacy entries is expected to be small.

To identify all legacy entries:

```bash
curl -s http://127.0.0.1:6969/api/agents/archived \
  -H "Authorization: Bearer $(cat data/.auth_local_token)" \
  | jq '.[] | select(.archive_container) | {id, archived_slug, archived_at}'
```

---

## Troubleshooting

**Archive returns 503 "The container service does not answer".**
Nothing was changed. Check that incus is running (`incus list`) and retry.

**Archive returns 500 "could not stop" or "could not create snapshot".**
The agent was put back as it was. Check the container, then retry:

```bash
incus list taos-agent-<slug>
```

**Agent listed as `failed` with "Removing did not finish".**
Fix the cause named in the error (for example a full disk) and run Remove again.

**Restore returns 409 "This agent never had a container".**
There is nothing to restore. Create the agent again, then purge the entry.

**Restore returns 409 "The kept container of this agent is missing, running or
belongs to another archive".**
Check `incus list` and `incus config show taos-agent-<slug>`. If the container
was started by hand, stop it and retry.

**Archive returns 500 "snapshot name conflict".**
A snapshot named `taos-archive-<ts>` already exists on this container from a
prior run within the same UTC second. This is rare. List existing snapshots:

```bash
incus info taos-agent-<slug>
```

If a stale `taos-archive-*` snapshot is present from a failed prior attempt,
delete it with `incus snapshot delete taos-agent-<slug> <snapshot-name>` and
retry.

**Restore returns 500 "snapshot not found".**
The `snapshot_name` recorded in `config.yaml` does not exist on the container.
Possible causes: the snapshot was deleted manually, or the container was
destroyed and recreated outside taOS. Check:

```bash
incus info taos-agent-<slug>
```

If the snapshot is absent and no tarball export exists, the agent state is
unrecoverable. Purge the archive entry to clean up config.

**Restore returns 500 "could not rename".**
A container named `taos-agent-{final_slug}` already exists. The slug
resolution loop should prevent this; if it happens it indicates a race or
a manually-created container. Identify and remove the conflicting container
with `incus list`, then retry.

**Restored agent is listed as `stopped` or `failed`.**
`stopped` means its container did not start, or did not get its new
credentials: press Start. Until 1.0.0-beta.64 a
restored agent stayed `stopped` although it ran; the next start of taOS corrects
that. `failed` means it was already `failed` when removed; it is not
started.

**Env rewrite failed (set_env returns error).**
The container must be stopped but present for `incus config set environment.*`
to succeed. If the container is in an unexpected state after snapshot restore,
check `incus list` and force-stop if needed, then re-run the restore call.
The restore endpoint is idempotent on the env-rewrite step if the snapshot is
already restored.

**systemctl restart openclaw failed inside container.**
The openclaw service may not be installed (e.g. a non-openclaw framework agent).
This is a soft failure — the env var is set correctly via `incus config`; the
service unit will pick it up on next start. For openclaw agents, run:

```bash
incus exec taos-agent-<slug> -- systemctl status openclaw
```

If the unit is failed, inspect `incus exec taos-agent-<slug> -- journalctl -u openclaw -n 50`.

---

## Related

- `docs/design/framework-agnostic-runtime.md` — "Agent archive / restore"
  section for the design rationale; "Why the pivot" section for the full
  reasoning behind snapshot-based archives
- `docs/design/architecture-pivot-v2.md` — full decision record; §3 covers the
  snapshot archive and restore flows; §8 covers the evolved thesis
- `tinyagentos/routes/agent_remove.py`: `archive_agent_fully`
- `tinyagentos/routes/agent_archive.py`: restore and purge
- `tinyagentos/containers/kept.py`: lookup, plain snapshot, archive marks
