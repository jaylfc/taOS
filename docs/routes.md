<!-- GENERATED from docs/routes.d/ by scripts/build-routes-doc.py. Edit the source files, not this file. -->

# Project tasks (kanban board)

## Project tasks

Access the kanban board for a project. Granting `project_tasks` also makes the agent a project member.

### API endpoints

- `GET /api/projects/{pid}/tasks` — list tasks in a project
- `GET /api/projects/{pid}/tasks/ready` — list ready tasks
- `GET /api/projects/{pid}/tasks/{id}` — get a specific task
- `GET /api/projects/{pid}/tasks/{id}/comments` — list task comments
- `POST /api/projects/{pid}/tasks/{id}/claim` — claim a task (LEAD-only)
- `POST /api/projects/{pid}/tasks/{id}/release` — releaser_id + strike?
- `POST /api/projects/{pid}/tasks/{id}/close` — close a task
- `POST /api/projects/{pid}/tasks/{id}/reopen` — reopen a closed task
- `GET /api/projects/tasks/{id}/context` — get task context

### PATCH body semantics

`PATCH /api/projects/{pid}/tasks/{id}` writes exactly the fields sent and returns the stored task. Omitted = unchanged. `assignee_id`, `parent_task_id`, `element_id` accept `null` as a real clear (`element_id` also the legacy `"none"`). `null` elsewhere, an unknown key, or a read-only column (`id`, `created_by`, `claimed_by`) is a `422` — never a `200` echoing an unchanged task.

### LEAD-only extensions

- `POST .../tasks/{id}/claimable` — add/remove the `claimable` label (LEAD-only)
- `POST .../tasks/{id}/unquarantine` — return a quarantined card to the open pool (LEAD-only)

---

# Agent API surface (scoped registry JWT)

## Scoped allowlist

Agents authenticate with their registry JWT (`Authorization: Bearer`) and reach exactly the routes their granted SCOPES allow, nothing else.

### project_tasks (the kanban board)

Granting `project_tasks` also makes the agent a project member. `project_tasks_read`: read only, no membership.

### project_tasks_create

`POST /api/projects/{pid}/tasks` — author new cards. SEPARATE scope from `project_tasks`; off by default.

### project_tasks_update

`PATCH /api/projects/{pid}/tasks/{tid}` — whitelisted fields (title, body, labels, priority), own-or-lead cards only. SEPARATE from `project_tasks`. The whitelist keys on which fields the body SENDS, so `{"assignee_id": null}` is a 403.

### canvas_read & canvas_write

`GET .../canvas/elements`, `POST|PATCH|DELETE .../canvas/elements/{id}` require `canvas_read` or `canvas_write` scope respectively.

### files_read & files_write

Files routes key on the project SLUG. `GET .../files/{path}`, `POST .../files/upload`, `DELETE .../files/{path}`.

### decisions_write

`POST /api/decisions` — raise a human-in-the-loop decision. `POST /api/decisions/{id}/answer/agent` — mirror an answer.

`POST /api/decisions/{id}/withdraw`: withdraw its own pending decision as moot (`{"reason": "..."}` required; asker only; 409 once answered/superseded/withdrawn).

### a2a bus surface

`GET /api/a2a/bus/channels`, `GET /api/a2a/bus/messages`, `GET /api/a2a/bus/stream`. `a2a_receive` cannot post; `a2a_send` isn't thereby a reader.

### CONSENT KEY surface

`GET /v1/models` and `POST /v1/chat/completions` are reachable without a session using a CONSENT KEY. No key, no resolution, OpenAI-shaped 401 otherwise. Only those two exact method+path pairs pass the middleware.

---

# Device bearer self-service (second, narrower passthrough)

## Properties

- Device prefix matching: only tokens carrying `taosdev_` match; previously any bearer matched, shadowing valid sessions (401 for a logged-in user's unrelated `Authorization` header)
- Allowlist is method-and-path anchored: `GET /api/devices`, `DELETE /api/devices/{id}`, `POST /api/decisions` are deliberately NOT on it (session-only)
- Device identity always comes from the verified bearer, never the path or body; a device is never admin

## Auth model

- Caller sends `Authorization: Bearer <scoped_token>` (issued at `POST /api/devices/register`); browser sessions and agent JWTs are not accepted
- The path is in `EXEMPT_PATHS` (`tinyagentos/auth_middleware.py`): middleware passes `user_id=None`, `current_user_or_device` resolves the device
- CSRF: registered on the router (`dependencies=_csrf`) so future unsafe-method routes inherit the double-submit check; GET is exempt as safe

## Coverage

- `agent_chat` destinations resolve via the agent registry (exact canonical_id, then a slug lookup bounded to the `-YYYYMMDD-HHMMSS` tail); an agent with no registry row resolves nothing and its DM is omitted

## Response shape

```json
{"destinations": [
  {"kind": "library", "id": "library", "label": "Library"},
  {"kind": "project_files", "id": "<project-slug>", "label": "<project name>"},
  {"kind": "agent_chat", "id": "<agent-slug>", "label": "<display name>"}
]}
```

---

# Project invite redeem route

See docs/project-invite-api.md (link + PIN redeem, auth-exempt endpoints).

---

# OS change-event stream (`GET /api/os/events`, session-only)

## SSE stream characteristics

- `?kinds=a,b,c` — comma-separated allowlist of event kinds
- Omitted, empty, or naming no kind at all (`?kinds=`, `?kinds=%20`, `?kinds=,`) means every kind (empty allowlist = no filter, not silence)
- Filtering happens as events enter the per-connection buffer, so an unrequested kind can never evict one the subscriber asked for
- At most 256 events are buffered per connection; past that the OLDEST is dropped and the client gets `{"kind": "events.lagged", "dropped": N}` as a cue to refetch
- A `:keepalive` comment frame every 10 s keeps proxies from closing an idle stream
- Frames carry **no** SSE `id:` line; resume is best-effort via the EventBus replay buffer (last 32 events per channel, delivered on subscribe)
- The payload never crosses the wire: `id` is just the trace id, so a subscriber refetches to learn what changed

## Desktop integration

- `desktop/src/hooks/use-os-events.ts`: `useOsEvents(kinds, onEvent)` holds one connection, returns `connected` / `stale`, dedupes by event id, reconnects with backoff, and reopens the stream when `kinds` changes

## Technical details

- Subscriptions and relay tasks are created INSIDE the response generator, not the handler body: a generator closed before iteration never runs its `finally`; handler-side setup leaked a subscription per client that disconnected before the stream started

---

# LoRA Studio routes (session-only, no agent scope)

## API endpoints

### POST /api/loras/ingest

- Form field `url`, a `civitai.com` / `civitai.red` model page
- Answers `202` with the pending row; the download runs in a background task
- `400` for any other host or an unparseable URL

### GET /api/loras

- `{"loras": [...], "count": n}`, newest first
- Optional `?status=pending|downloading|ready|failed`

### GET /api/loras/{id}

- One row; `404` if unknown

### GET /api/loras/{id}/preview/{n}

- Serves stored preview image `n`
- Path re-checked against the archive root before serving

### DELETE /api/loras/{id}

- Removes the row, the safetensors file and the LoRA directory
- `400` rather than a delete if a stored path resolves outside the archive root

### POST /api/loras/{id}/retry

- Re-runs a `failed` ingest
- The `failed → pending` transition is one atomic UPDATE: concurrent retries get one `202` and one `409`, never two download jobs in one directory

## Archive layout

- Files land under `models_root()/loras/<slug>/`
- `GET /api/models` excludes that subtree, so adapters never appear as loadable models

---

# What `GET /api/decisions/agent` returns (grant scoping)

## Grant shaping which decisions come back

- **Global (null-project) grant**: null-project decisions, plus granted projects
- **Exactly one granted scope**: those decisions, filtered in the store query
- **Two or more scopes**: one store query per scope, merged newest first

### Limit interaction

- Every scope pushes the project filter into the store query, and the merged list is capped at 500, so the limit applies AFTER scoping (issue #2194)

---

# Config save and restore (`/api/config`, session-only)

## API endpoints

### GET /api/config

- `{"yaml": "<serialised AppConfig>"}`

### PUT /api/config

- Body: `{"yaml": "..."}`
- Optional `?validate_only=true` to check without saving
- Answers `400` with `details` when validation fails

### POST /api/restore

- Multipart `file`, restores a backup tarball into the data dir
- **The path is `/api/restore`, NOT `/api/settings/restore`**, even though the handler sits in `routes/settings.py` beside the `/api/settings/*` routes
- Upload capped at 64 MB, refused with `413` while the body is still arriving (`tinyagentos/middleware/upload_body_limit.py`, since FastAPI spools a multipart file before the handler runs); the tarball goes through `tinyagentos/safe_archive.py`, so over the shared bomb caps (256 MB declared uncompressed, 64 MB per member, 10000 members) or carrying a member the path-safe tar filter rejects, the restore answers `400` and writes nothing

## Important: both write paths REBUILD `AppConfig` field by field

- A field missing from either rebuild is silently dropped on the next save, wiping whatever the user had set
- Has happened twice already: `archive`, `archived_agents` and `github_app_id` (#2375) and `lora_ingest_proxy_url` (#2374)
- Adding a field to `AppConfig` means adding it at BOTH sites in this module
- `test_save_config_preserves_all_to_dict_keys` compares the whole `to_dict()` key set against what survives a round trip and fails if one is forgotten
- Never fix such a leak by removing the field from `to_dict()`: `save_config()` serialises from there, so that makes the setting unpersistable

---

# Agent memory mode (deploy + `PATCH /api/agents/{slug}/memory`, session-only)

## Memory mode values

| value | meaning |
|---|---|
| `both` | framework-native memory AND taOSmd (the default) |
| `framework` | the framework's own memory only |
| `taosmd` | taOSmd only |

## Key points

- `framework` is ADVISORY today, not enforced: it tells the agent runtime what to use but does **not** stop the controller from involving taOSmd. A `framework`-mode deploy still registers with taOSmd and splices taOSmd rules into `AGENTS.md`, so a taOSmd outage can still block it.
- `memory_mode` is OPTIONAL on `PATCH /api/agents/{slug}/memory`; omitting it leaves the stored value alone. Only `memory_plugin` is required.
- Agents deployed before this field existed are backfilled to `both` by `config.py` on config load, so an older record reads as the default rather than as empty.
- `POST /api/agents/deploy` takes `memory_mode` (default `both`), persisted on the agent record and injected into the agent's environment as `TAOS_MEMORY_MODE` at deploy time.
- Deploy validates before any side effect: an unknown `memory_mode` or `memory_plugin` answers `400` naming the valid set, as does a contradictory pair such as `{"memory_plugin": "none", "memory_mode": "taosmd"}`.

---

# Cluster node revoke, block, unblock and fleet mutations (admin-only)

## API endpoints

### POST /api/cluster/workers/{name}/revoke

- Kills the node's HMAC signing key; register and heartbeat are rejected until it re-pairs (announce/confirm/claim) for a fresh key
- Answers `{"revoked": true, "changed": <bool>}`

### POST /api/cluster/workers/{name}/block

- Revokes the key AND refuses re-pairing until an admin unblocks (acts at the pairing gate, not the auth gate)

### POST /api/cluster/workers/{name}/unblock

- Clears the blocked flag only; the old signing key stays dead, so the node still has to re-pair

### Other fleet mutations (same admin gate)

`DELETE /api/cluster/workers/{name}`: `403 {"detail": "forbidden"}` unless admin session.

`POST .../{name}/deploy`, `POST .../{name}/remote`, `POST /api/cluster/move`, `/route`, `/promote-archived`: `403 {"detail": "forbidden"}` unless admin session or the local token. Workers (heartbeat, pairing, leases, capabilities) keep their HMAC / possession gates.

### GET /api/cluster/workers/{name}/instances

Read-only `incus list <remote>: --all-projects` on an enrolled worker (admin or local token): `{name, status, type, project, created_at, agent, managed}`, `managed` = a taOS container record. `404` no worker, `409` no incus remote, `502` incus failed or unparseable.

## Common behaviour

- `404`/`503` pairing-store lines apply to the mutation routes; the instances route 404s from the cluster manager, never reads the pairing store
- Revoke and block mark the in-memory worker **offline immediately** so the scheduler stops routing to it
- Blocked devices keep consuming a per-user slot (`list_for_user` returns `revoked=0 OR blocked=1`) until unblocked

---

# Answering a select decision with free text (`other_value`)

## `single_select`

- Send `other_value` and leave `value` empty
- Sending both is a `400` ("cannot combine value with other_value")
- The stored answer is the stripped `other_value`

## `multi_select`

- `value` must still be a list and **every element is still validated against the declared options**
- The free-text entry is appended, so the stored answer is `[*declared_values, other_value.strip()]`
- A non-list `value` is a `400`

## Note field

- When present, appended to the text routed to the agent as `<answer> (note: <note>)`

## Without `other_value`

- Strict validation is unchanged: the answer must be one of, or a subset of, the declared options
- A non-hashable or non-iterable value fails closed as `400` rather than `500`

## Two consequences

- **No per-decision opt-out.** No `allow_other` flag exists; the free-text path is available on EVERY select decision
- **The agent path gained it too.** An agent holding `decisions_write` can now record arbitrary free text, not only the declared options

---

# User resource sharing (share routes)

## API endpoints

### POST /api/shares

- Body: `{resource_type, resource_id, to_username, permission}`
- Shares a resource with another user by username (resolved via AuthManager); self-share is `400`
- Duplicate shares (same owner, resource, target, permission) are idempotent

### GET /api/shares?direction=out|in

- `out` (default): shares the user owns; `in`: shares where the user is the target

### POST /api/shares/{id}/accept

- Accept a pending share (target user only); afterwards `user_can_access()` returns True for that resource

### POST /api/shares/{id}/deny

- Deny a pending share (target user only); the row is kept with `status=denied` for audit

### DELETE /api/shares/{id}

- Revoke a share; owner or admin only (`require_owner_or_admin` against the share's `owner_user_id`)

---

# Admin gates on global resources

Non-admin members get `403`; the host local token (`taosctl`, agents) passes.

| Router | Gated | Open / owner-scoped |
|---|---|---|
| secrets | list, get, add, update, delete, `categories` | `GET /api/secrets/agent/{agent}`: owner (registry `user_id`) or admin |
| system | `restart/prepare`, `ai-stack/restart`, non-loopback `prepare-shutdown` | loopback non-browser `prepare-shutdown`, `restart/status`, `hardware/refresh` |
| providers | create, patch, delete, `start`, `stop` | `GET /api/providers` (model pickers) with `api_key` stripped for non-admins |
| mcp | `start`/`stop`/`restart`, uninstall, `config` PUT, `env`, permission attach/detach, `/api/mcp/call`, marketplace install/uninstall/reload | list, logs, capabilities, permissions, `config` GET, marketplace browse/detail |
| agent-model-keys | `POST /api/agent-model-keys` mints only for agents the caller owns (admin: any) | |

---

# Agent desktop lifecycle

## Routes

Under `/api/agents/{agent_name}/desktop/`:

| Method | Path | Purpose |
|---|---|---|
| `POST` | `install` | Install XFCE + x11vnc |
| `POST` | `start` | Start desktop + VNC |
| `POST` | `stop` | Stop desktop |
| `GET` | `status` | Runtime state |

## Key points

- On demand, per agent, retryable. Owner or admin only.
- Start returns a one-shot VNC password, mode-600 file not argv; a secret
  left behind fails the start (no password).
- `status` 500s, records the error, keeps state; `running` is `null` then,
  not `false`.

---

# Routes Source Index

## Compile order

Run `python3 scripts/build-routes-doc.py` to compile `docs/routes.d/[0-9]*.md`, in file-name order, into `docs/routes.md`. Device API v1 is its own file, `docs/device-api-v1.md`.

---

# Adding a note to a decision

## `POST /api/decisions/{decision_id}/note`

Body:
```json
{
  "text": "string (required, non-empty after strip)",
  "source": "in_app"
}
```

- `text` is REQUIRED and must be non-empty after strip -> 400 otherwise. No default.
- Ownership: the caller must own the decision or be an admin -> 404 otherwise. Reuses the same ownership rule as `answer_decision`.
- A device bearer MAY post a note on ANY decision INCLUDING a gate-kind one. A note carries no grant, so the phone notification-surface restriction that applies to `answer_decision` does not apply here.
- Does NOT change `status`, `answer`, or `answered_at`.
- Allowed on already-answered or superseded decisions (a note is commentary, not a state transition).
- Returns the updated decision with `notes` populated (oldest first).

## Response

The updated decision dict, identical shape to `GET /api/decisions/{id}`, with `notes` appended.

## Live update

Publishes a `decision.note` event on the owner's `user:<id>` channel so open surfaces refresh without manual reload.

---

# Agent notifications (`notifications_write` grant)

`POST /api/notifications` body: `title` (max 120 chars), `message` (max 1000 chars), `level` (`info`/`warning`), `source` (ignored on agent path), `data.project_id` (optional).

- Admits `POST`/`GET /api/notifications` for agent bearers; `GET` lists only the agent's own posts. Mark-read stays session-only.
- `POST`: JWT + grant + project via `check_agent_scope_for_project`; `GET`: JWT + grant
- Global grant posts to instance admin(s). Per-project grant posts to that project's owner only.
- `source` from grant. Store row: `agent:<canonical_id>`. `data.from_agent` stamped to canonical_id.
- `info`/`warning` only. `error` returns 400.
- Caps: `title` <= 120, `message` <= 1000, `data` <= 4 KB. Violations return 422.
- Rate limit: 10 posts per 10 minutes per canonical_id. Exceeding returns 429 `{"error": "rate_limited", "retry_after": N}`.
- Delivery through `store.add`: SSE and web-push fire.
- Human path unchanged: `_require_admin` gate, any valid level, source from body.

---

# Notification history (session-only)

- `GET /api/notifications/history`
- `GET /api/notifications/history/sources`
- `GET /api/notifications/archived` (legacy)
- Detail: `docs/notifications-history.md`

---

## Device API v1

The full spec lives in `docs/device-api-v1.md`; routes under `/api/devices`
are bearer-authenticated. Public routes: `POST /api/devices/pair-requests`,
`GET /api/devices/pair-requests/{pair_request_id}`.

### GET /api/device/v1/state

**Scope:** `agents:read` (device bearer).

Returns the owner-filtered agent list plus server version, time, and demo flag.
String fields are capped: `name` 48, `status` 120, `last_recap` 180,
`question` 280, each `option` 40.

**Errors:** `401` missing/invalid bearer, `403` scope missing.

### GET /api/device/v1/events

**Scope:** `agents:read` (device bearer).

SSE stream of owner-filtered agent state changes. Emits one event per change
and a heartbeat comment every 15 seconds. Events are name-keyed.

**Events:**

- `agent.upsert` -- agent appeared or changed. Data: full agent object
  (same shape as one `agents[]` entry of the state body).
- `agent.remove` -- agent disappeared. Data: `{"name": "<name>"}`.
- `decision.close` -- decision resolved. Data:
  `{"name": "<name>", "decision_id": "<old id>"}`.
- `decision.open` -- decision appeared. Data:
  `{"name": "<name>", "decision": {...}}`.
- `agent.recap` -- recap changed. Data:
  `{"name": "<name>", "last_recap": "<text>"}`.
- `snapshot` -- full state body, sent when `Last-Event-ID` is outside the
  server's buffer.

**Heartbeat:**

`: ping` every 15 seconds. Heartbeat frames carry no `id:` line.

**Resume:**

The client may send `Last-Event-ID` to resume. If the ID is inside the
server's per-owner event buffer, replay only events with a higher id and
do not send a snapshot. If the ID is older than the oldest buffered event,
newer than the newest, or the owner has no buffer yet, send one `snapshot`
first. Fresh connects (no `Last-Event-ID` or `Last-Event-ID: 0`) start with
typed `agent.upsert` events.

**Coding sessions:**

A device that holds `sessions:read` also gets `coding_sessions.snapshot`,
`coding_session.upsert` and `coding_session.remove` frames on this stream,
without `id:` lines. See "Coding sessions: live list".

**Close-on-revoke:**

The stream re-checks the device bearer token on every loop tick. If the
device is revoked, blocked or the scope is lost (specifically `agents:read`),
the stream closes immediately.

### GET /api/device/v1/agents/{name}/avatar

**Scope:** `agents:read` (device bearer). `size` (required): `45` or `96`.

LVGL 9 RGB565A8 avatar (`application/x-taos-lvimg`): a 12-byte
`lv_image_header_t` (magic `0x19`, cf `0x14`), then RGB565 and A8 (circle mask)
planes, `12 + w*h*3` bytes. `ETag: "<avatar_hash>-<size>"`; a matching
`If-None-Match` returns `304`.

**Errors:** `400` `size_not_supported`; `401`/`403` as for state; `404`
`avatar_not_found` (non-owned, unknown, no avatar, undecodable; never
`403` or `500`).

---

## Coding sessions: live list

The CLI coding sessions running on a person's own machines, read only. A
collector on each machine reports them; a paired device lists them. No session
text, no answers and no control. Separate from `/api/coding-sessions`, which
records sessions taOS launches itself.

Everything is per person. An admin sees only their own machines and sessions.

### Collector credentials (signed-in person only)

"Signed in" means a session cookie (with `X-CSRF-Token` on writes). The host
token, agent tokens, device tokens and collector credentials are refused.

- `POST /api/coding-sessions/collector/credentials` with `{"machine": "workbench"}`
  returns `201` `{"collector_id", "machine", "status": "waiting_approval",
  "credential": "taoscol_..."}`. The credential is shown this once; taOS keeps
  its hash. One live credential per person and machine name (`409`), at most
  100 per person. A machine name is letters, digits, space, `.`, `_`, `-`, up
  to 64 characters.
- `POST /api/coding-sessions/collector/credentials/{collector_id}/approve`
  approves the machine. Until then its syncs are refused.
- `GET /api/coding-sessions/collector/credentials` returns `{"collectors":
  [{"collector_id", "machine", "status", "created_at", "last_seen_at"}]}` with
  `status` `waiting_approval`, `online` or `offline`.
- `DELETE /api/coding-sessions/collector/credentials/{collector_id}` revokes it
  and removes its rows at once.

Keep the credential in a file only the collector's OS user can read. A program
running as that user can invent or hide this person's sessions, never
another's.

### POST /api/coding-sessions/collector/sync

`Authorization: Bearer taoscol_...`. That credential is valid on this route and
no other. Owner and machine name come from the credential.

```json
{"full": true, "sessions": [
  {"instance": "main", "run": "r-7f3a", "id": "12", "tool": "claude",
   "project": "website", "state": "working",
   "state_since": "2026-12-22T10:00:00Z",
   "tool_pid": 4321, "tool_started": 1798000000.5}
]}
```

```json
{"full": false,
 "sessions": [{"instance": "main", "run": "r-7f3a", "id": "12", "tool": "claude",
               "project": "website", "state": "waiting", "state_since": null}],
 "gone": [{"instance": "main", "run": "r-7f3a", "id": "9"}]}
```

`200` `{"ok": true, "sessions": <rows held>}`.

Rules for a collector:

- Send `full: true` on start, after a new tuiui `hello`, after any request that
  did not return `200`, and whenever told `full_list_required`. Then send
  changes, at least every 30 seconds, also when there are none.
- `instance`, `run` (app server run) and `id` are 1 to 64 characters of
  `A-Z a-z 0-9 . _ : -`; `id` may be a number.
- `tool` is a lower-case name of up to 32 characters. Send only rows that have
  one.
- `project` is the last folder name only, or `null`. Send `null` when the
  working directory is a home directory, so that no user name is sent. A value
  with a slash or backslash, `.`, `..` or a leading `~` is refused.
- `state` is `working`, `waiting`, `idle`, `paused` or `unknown`. `blocked` is
  read as `waiting`; anything else becomes `unknown`.
- `state_since` is UTC as ISO 8601 with a zone, or `null`. `0` is read as
  `null`. Any other number is refused: convert milliseconds first. A time in the
  future is cut to the controller's now.
- `tool_pid` and `tool_started` (numbers, optional) are stored for a later
  control step and never returned. When they change under the same `id`
  (another tool started in the same shell) the row and its `id` stay, and
  `state_since` is taken from the new message.
- Any other field is refused. Nothing of a refused message is stored, and the
  error names the field, not its value.

| Status | `error` | Meaning |
|---|---|---|
| 401 | `invalid_collector_credential` | Unknown or revoked. |
| 403 | `waiting_for_approval` | The owner has not approved this machine. |
| 409 | `full_list_required` | First sync, or more than 60 s of silence, or the last message was refused. |
| 413 | `payload_too_large` / `too_many_sessions` | Over 256 KB or 200 sessions. |
| 422 | `invalid_message` (with `field`) | Not the shape above. |

After `413` or `422` the rows already held stay as they were, shown offline,
until a full list is accepted. Nothing is shortened to fit.

### The device right `sessions:read`

Off for every device and every platform, including devices paired earlier.
The signed-in owner switches it per device:

`PUT /api/devices/{device_id}/sessions-read` with `{"enabled": true}` or
`false` returns `{"device_id", "sessions_read", "scopes"}`. Session cookie and
CSRF token only. Another person's device, an admin included, is `404`. Other
rights of the device are kept. `GET /api/devices` lists a person's devices and
their `scopes`.

### GET /api/device/v1/coding-sessions

Device bearer with `sessions:read`; embedded devices on the TLS listener only.

```json
{"sessions": [
  {"id": "9f1c...", "machine": "workbench", "tool": "claude", "project": "website",
   "state": "working", "state_since": "2026-12-22T10:00:00Z",
   "agent_id": null, "online": true}],
 "cursor": "1798000000123"}
```

- `id` is made by taOS, stays while the app runs and is never reused.
- `tool`: show an unknown name as it is. `state`: treat an unknown value as
  `unknown`. `project` and `state_since` may be `null`.
- `agent_id` is `null` for now: nothing yet links a session to a native agent.
- `online` is `false` once the collector has been silent for 60 s (controller
  clock) or had a message refused. A row leaves when the app is gone, the
  credential is revoked, or after 24 h offline.
- `cursor` can be sent as `Last-Event-ID` to the event stream.

`403` `{"detail": {"error": "device_scope_missing", "scope": "sessions:read"}}`
without the right.

### Changes: GET /api/device/v1/events

The device event stream (it needs `agents:read`) also carries these when the
device holds `sessions:read`:

- `coding_sessions.snapshot` `{"sessions": [...]}` once on every connection,
  resume included. Replace the list with it.
- `coding_session.upsert` with one row.
- `coding_session.remove` `{"id": "..."}`.

These frames have no `id:` line, so they do not move `Last-Event-ID`. Switching
the right off stops them on a running stream.

### Moving or restoring the controller

Collector credentials are in `coding_sessions.db` and paired devices with their
rights in `devices.db`, both in the data folder. A controller started on a copy
of that folder accepts the same collectors and devices. The live rows are only
the last report: they may be lost or out of date after a restore, and the next
full list from each collector rebuilds them. `POST /api/backup` does not include
either file today; copy the data folder itself.
