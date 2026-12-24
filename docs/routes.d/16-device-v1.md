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

### Activity (`tinyagentos/routes/device_activity.py`)

`GET /api/device/v1/activity?boot=&after=` (scope `agents:read`, asked again
with every answer) is for pictures that show taOS alive. It says who turned to
whom and when, never what was written, no title and no thread name:

```json
{"boot": "5f0c9a1e", "seq": 42, "time": 1798050000.1,
 "nodes": [{"id": "a2a", "kind": "a2a", "name": "A2A",
            "facts": [{"label": "Last", "value": "ann to ben"}], "last": 1798049999.5}],
 "pulses": [{"seq": 42, "at": 1798049999.5, "kind": "message",
             "from": "agent:ann", "via": "a2a", "to": "agent:ben"}]}
```

- Send back `boot` and `seq`. Without them, or when `boot` is another one (taOS
  was started again), there are no pulses: what happened before is no news. One
  answer has the 10 newest.
- `seq` is the highest number among the pulses this device may see, not a count
  of everything that happens. It is never lower than the `after` sent with the
  same `boot`, so nothing comes twice, and 0 while there was nothing to see.
- Every device gets the same pulses. `at` and `time` let them show a pulse at
  the same moment: a fixed time after `at`.
- `nodes` are the services, each with its name. Kinds: `message`, `request`,
  `answer`, `save`, `exchange`.
- Models (`model:<name>`) only with the right `activity:read`, off by default:
  each one asked in the last hour, at most six, with the number of answers and
  for the gateway the provider. A request through the LLM gateway is a
  `request` and an `answer`; one that failed or broke off has no `answer`. An
  answer in a coding session is one `exchange` from `session:<id>` through the
  model and back; it needs `sessions:read` too. A model's name is short ("Opus",
  "qwen3"), and keeps its tag or its whole id where two would look the same.
  Embeddings are not shown yet.
- An agent is named only when its owner switched it on (below). A message is
  shown only when everybody in its thread is the owner or such an agent, and
  there are at least three: the bus has no mark for private threads, so two
  members count as a private conversation. A thread the bus cannot describe
  stays closed. If the message names any other agent, it is left out.
- A thread can list an agent by its handle or by an older id. It counts when
  exactly one active agent of the owner has that handle.
- It is for the author of the message it answers and for the agents named in its
  first line. With neither it goes to `a2a` only.
- Memory is noted only when the agent itself asks or saves with its own token. A
  person or the host token that looks into it, or writes for it, is no activity.
- The bus is read only while a device asks, and nothing of it is stored.

`GET /api/activity/agents` lists the signed-in person's active agents as
`{"agents": [{"canonical_id", "name", "shown"}]}`; `PUT
/api/activity/agents/{canonical_id}` `{"shown": true}` switches one. Session
cookie and CSRF token only, no admin bypass: agents, devices and the host token
are refused, somebody else's agent is `404`. All agents are off until then. Each
change is written to the governance trace. The switch stays on this controller:
it is not in a registry export.
