# Device API v1

Single source of truth for the firmware repo. All routes under `/api/devices`
are bearer-authenticated. The following routes are public (no bearer token):

- `POST /api/devices/pair-requests`
- `GET /api/devices/pair-requests/{pair_request_id}`
- `POST /api/devices/pair-requests/{pair_request_id}/scan`

## Pairing

### POST /api/devices/pair-requests

**Scope:** public for a device that sends `poll_secret_sha256`. A request
belongs to the device that made it: the device makes 32 random bytes, keeps
them, sends their SHA-256 when creating and the bytes themselves on every poll.
Without the field a sign-in is needed, as for any other route; an `embedded`
request without it is refused even then.

**Length caps / validation:**

- `platform`: required, one of `ios`, `android`, `watchos`, `wearos`,
  `embedded`. Unknown returns 400.
- `display_name`: optional, max 200 chars; control and formatting characters
  (line breaks, direction overrides, zero width) return 400.
- `push_token`: optional, max 4096 chars.
- `poll_secret_sha256`: always required for `embedded` (`400` without it), and
  for any platform without a sign-in. 64 hex characters, the
  SHA-256 of the 32 raw bytes (not of any text form of them).

**Request:**

```json
{
  "platform": "ios",
  "display_name": "My Phone",
  "push_token": "apns-token",
  "poll_secret_sha256": "<64 hex characters>"
}
```

**Response 200:**

```json
{
  "pair_request_id": "550e8400-e29b-41d4-a716-446655440000",
  "verify_code": "123456",
  "pair_method": "qr",
  "server_cert_fingerprint": "ab:cd:ef:..."
}
```

`pair_method` is the method the controller stored (`qr` or `pin`, see "Pairing
by QR code"). A device that asked for one MUST stop, asking for a taOS update,
when the field is missing or differs: an older controller ignores the request.

`server_cert_fingerprint` is the SHA-256 colon-hex fingerprint of the
controller's own TLS certificate (computed over the DER encoding). It is
returned as a cross-check only: the device MUST display and pin the
fingerprint it computes from its own TLS handshake, and MUST abort with
`pair_fingerprint_mismatch` if the handshake value differs from this field.

**Error codes:**

- `400` -- invalid `platform`, or control characters in `display_name`.
- `422` -- a field over its length cap, or a body not sent as `application/json`.
- `409` -- no admin user exists yet (instance not onboarded).
- `429` -- too many pending requests (the pending cap, 5), or more than 3 in 10
  minutes from one address without a sign-in (with `Retry-After`). Callers on a
  local network (IPv4, IPv6 link-local or ULA, or a /64 the controller is in) are
  counted by exact address, other IPv6 callers per /64.

A new `embedded` request without a sign-in ends the open `embedded` requests from
the same exact address (they read `expired`), so a device that restarted or was
locked shows its new code at once. Behind a proxy, where several devices share
one address, nothing is ended.

The Decision for a platform that sends no code back says that no code was checked.

A request expires after 10 minutes and then no longer counts towards the cap.
While five are waiting no new device can pair, and the Decision each one raised
stays in the owner's list after it expires; approving an expired one mints
nothing. Behind a reverse proxy all devices share the proxy's address and so
one per-address allowance.

### GET /api/devices/pair-requests/{pair_request_id}

Send the header `X-Taos-Pair-Secret`: the 32 bytes as base64url without
padding (43 characters), never in the URL. The hash is over the decoded bytes. For a request made with `poll_secret_sha256` a wrong or missing secret
answers the same `404` as an unknown id, signed in or not. `scoped_token` is in
one answer only. A request made without the field can only be polled with a
sign-in.

**Scope:** public (capability is the path parameter).

**Response 200 (pending):**

```json
{
  "pair_request_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending"
}
```

`verify_code` is present only on the creation response (POST); it is NEVER
surfaced on the poll (GET) or in the Decision. The Decision raised to the
admin includes `server_cert_fingerprint` in its metadata for reference.

**Response 200 (accepted):**

```json
{
  "pair_request_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "accepted",
  "device": {
    "device_id": "550e8400-e29b-41d4-a716-446655440001",
    "platform": "ios",
    "display_name": "My Phone",
    "user_id": "admin-uuid",
    "registered_at": 1727640000
  },
  "scoped_token": "taosdev_..."
}
```

`scoped_token` is one-time: it appears only on the first accepted poll.

**Response 200 (denied / expired):**

```json
{
  "pair_request_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "denied",
  "reason": "closed"
}
```

`reason` comes with `denied` only: `"closed"` when the owner closed the pairing
dialog (the device may ask again after a minute), `"denied"` when the owner
refused it. A client that ignores the field reads a refusal either way.
An approved pairing whose device entry is gone before the device got its token
(the owner's account was removed, for example) also answers `denied` with
`"denied"`: no token will come, so stop polling.

An expired request returns the same shape with `"status": "expired"` and no
`reason`.

**Error codes:**

- `404` -- `pair request not found`.

## Pairing by QR code (`embedded`)

An `embedded` device is approved only after it has scanned a QR code from the
owner's screen. Other platforms pair as before.

1. The device creates the request as above (`platform: "embedded"`,
   `poll_secret_sha256`).
2. The owner's signed-in desktop opens a dialog (the web one is #4957, the
   native one #4953) with the device's name,
   platform, address and a QR code. Approve stays inactive.
3. The device scans the QR code. Its text is
   `taos-pair:1:<fingerprint>:<scan secret>`: the SHA-256 of the certificate of
   the device TLS listener as 64 hex characters (no colons), then a 43 character
   base64url secret.
4. The device MUST compare the fingerprint with the certificate of its own TLS
   connection before sending either secret again, and stop if they differ.
5. The device reports the scan (below). The dialog unlocks Approve.
6. The owner approves or denies. The device collects its token by polling.

### POST /api/devices/pair-requests/{pair_request_id}/scan

**Scope:** public. Header `X-Taos-Pair-Secret` as for the poll, body
`{"scan_secret": "<43 characters>"}`.

| Status | Meaning |
|---|---|
| 200 `{"status": "scanned"}` | Recorded. Nothing is granted until the owner approves. The same code from the same device answers this again and changes nothing until `expires_at`, while the request is open or approved: retry after a lost answer. After `expires_at` it is `403`. The device collects its key by polling and does not need the repeat. |
| 404 | Unknown request, or wrong or missing device secret. |
| 403 | Wrong scan secret or PIN, or the request has ended. Counted only when the device secret was right. |
| 429 | Five wrong scan secrets. The request can no longer be scanned: start again. |

The scan secret is accepted once and ends with the request. A request also ends
(`expired`) when the device listener's certificate has been renewed since it was
made.

### A device without a camera: `pair_method: "pin"`

The create body takes an optional `pair_method`: `"qr"` (default) or `"pin"`;
anything else is `400`.

1. The device creates the request with `"pair_method": "pin"`.
2. The owner's dialog shows a six digit PIN (leading zeros count) under the same
   connection rule as the QR code. It is not `verify_code`, and it is in no
   answer to the device, no Decision, event or log.
3. The owner types it on the device, which sends `{"pin": "123456"}` to the scan
   route with `X-Taos-Pair-Secret`. The answers are those of the scan route; the
   PIN is accepted once (repeats as above) and five wrong ones lock the request. Sending `scan_secret`
   for a PIN request, `pin` for a QR request, both or neither is `400`.
4. `state` becomes `scanned` and the owner approves as for a QR code.

**Limit.** Unlike the QR code, a PIN does not prove the controller's certificate
to the device, so a machine in between on the same network could relay it. Use
the QR code where the device has a camera.

Scan secrets and PINs are held in memory only: after a controller restart the
open requests cannot be completed, and pairing is started again on the device.

The Decision and the notification of an `embedded` request do not quote
`verify_code`: there is nothing to compare it with.

### The owner's dialog

Both routes need the signed-in session of the owner the request is addressed to;
tokens of every kind are refused.

- `GET /api/devices/pair-requests/active` returns `{"request": null}` or
  `{"request": {"id", "display_name", "platform", "address", "verify_code",
  "state": "waiting"|"scanned"|"locked", "expires_at", "pair_method": "qr"|"pin",
  "qr_text", "pin", "qr_unavailable_reason", "secure_port", "ask_rights"}}`, with `Cache-Control: no-store`. One request at a
  time, the oldest first. `qr_text` is given only over https, on the controller
  itself, or when both ends of the connection are tailnet addresses; otherwise
  `qr_unavailable_reason` says where to open it. Behind a proxy it needs https
  declared by `TAOS_TRUST_FORWARDED_PROTO=1`. Where the code is withheld,
  `secure_port` is the https port of the same controller, or null behind a proxy
  or with the listener off. `ask_rights` lists the rights the owner may switch on
  with the approval; send those chosen as `device_rights` in the decision body.
- `POST /api/devices/pair-requests/{id}/decision` with `{"approve": true|false}`,
  plus `"closed": true` when the dialog was closed rather than Deny pressed
  (CSRF token required) returns `{"status": "accepted"|"denied"}`, `404` for a
  request that is not yours, `409` for an approval before the scan or for a
  request that has ended. It answers the same Decision as the Decisions app.
  Closing the dialog is a Deny with `closed`. After five wrong codes `state` is
  `locked`, with no code or PIN: the person starts again on the device. Another
  waiting request is shown before a locked one.
- `ref` (also in `active`) is what the request's notification carries as
  `data.pair_ref`, never the id. A finished request's notification is archived.
- Event `device_pair_request` on the owner's `/api/events/stream`, payload
  `{"id", "ref", "state": "new"|"scanned"|"locked"|"ended"}`, to every open
  subscription of the owner. `ended` follows any answer (from the dialog, the
  Decisions app or another device) and a replacement by a newer request. On each
  event, on start, when the stream reconnects and when the page or window becomes
  visible again, call `active`. A request that times out sends no event: watch
  `expires_at`. Only the screen where the person answered shows a result; the
  others close without one.

After a Deny, requests from the same exact address open no dialog for 10
minutes; they still appear in Decisions. After a plain close it is one minute.
A request made during either pause shows once the pause is over, if it is
still open (one made before the Deny never opens a dialog again). The end of a
pause sends no event: a client asks `active` again (the desktop asks every 30
seconds while nothing is shown).

## Removing the pairing: DELETE /api/device/v1/self

The device's own key (`Authorization: Bearer taosdev_...`), no body. An
`embedded` device uses the device TLS listener. Needs no scope.

| Status | Meaning |
|---|---|
| 204 | The pairing is removed and the device is gone from the owner's list. Open event streams of that key end. |
| 401 (`detail`) | The key is already gone, or is not a device key. A sign-in or an agent token cannot use this route. |

It removes only the device the key belongs to; nothing in the request names one.
The owner removes a device with `DELETE /api/devices/{device_id}`.

Either way the association is removed completely: the device's row (key, push
token, name, rights), the pairing requests that made it (address, name, poll
secret hash) and any screen cast bound to it. A request already running with the
old key gets `401` and writes nothing; an answer that was already accepted before
the removal may still be stored. Answered Decisions and notifications keep
their text. Pairing again is a fresh pairing: a new `device_id`, a new key and
only the default rights. An approved pairing also clears the count of starts
from that address, so unpairing and pairing again is not rate limited; refused,
closed and expired starts still count. A block keeps the platform, name and push
token, which is what refuses that phone; unblocking removes those too.

### Device events

`GET /api/events/stream` (the signed-in owner's event stream) sends
`device.added`, `device.removed` and `device.changed` (blocked, or a right
switched), each with the payload `{"device_id": "..."}`. A client reads
`GET /api/devices` again on any of them.

## What a small device may answer

An `embedded` device with `decisions:answer` answers ordinary questions only:
type `approve_deny`, `single_select`, `multi_select` or `free_text`, with no
metadata. Every other question (pairing, grants, gates, project creation, any
other system question, and any kind it does not know) returns `403`
`{"error": "this device can only answer ordinary questions; answer this one from a signed-in screen"}`
and stays pending.

## TLS listener

Embedded-platform devices (platform `embedded`) MUST connect to the controller
over TLS on port **6974** (`TAOS_DEVICE_TLS_PORT`). Plain HTTP on port 6969
refuses embedded bearer tokens with:

```json
{"detail": {"error": "device_tls_required"}}
```

Phones, watches, and other legacy platforms continue to work over plain HTTP
on port 6969.

The controller generates a self-signed certificate on first boot and persists
it under the data directory (`device_tls.crt`, `device_tls.key`, mode 0600).
The fingerprint survives restarts. There is no automatic rotation in v1;
re-pairing is the only way the pin changes.

### Device pinning rule

1. The device opens a TLS connection to `:<TAOS_DEVICE_TLS_PORT>` and computes
   the SHA-256 fingerprint of the server certificate from the handshake.
2. The device displays the fingerprint to the user for manual verification.
3. The device includes the POST `/api/devices/pair-requests` response field
   `server_cert_fingerprint` in the same display.
4. If the two fingerprints differ, the device MUST abort pairing locally with
   error `pair_fingerprint_mismatch`. This is a device-side abort; the server
   never returns this error code.

The `server_cert_fingerprint` field in the POST response is a server-side
cross-check only; the authoritative value is always the one the device computes
from its own handshake.

## Coding sessions (read only)

`GET /api/device/v1/coding-sessions` and the `coding_session*` frames on
`GET /api/device/v1/events` need the `sessions:read` right. It is in no
platform's default: the signed-in owner switches it on per device. Without it
the list answers `403` `{"detail": {"error": "device_scope_missing", "scope":
"sessions:read"}}`. Request and response shapes are in
[coding-sessions-live.md](coding-sessions-live.md).

`GET /api/device/v1/coding-sessions/{id}/messages` reads the text of one session
page by page. It needs a right of its own, `sessions:content`, off for every
device until its owner switches it on, and a machine that shares text.

An entry's `id` is `P.n`. A device that dropped its oldest entries to save memory
gets them back with `before` set to the part of `newest` up to and including its
`-`, followed by `P` of the first entry it kept. That entry must have `n` 0: the
entries of one `P` always come together.

`GET /api/device/v1/coding-sessions/{id}/step?at=` gives the command and output
of one step, for a tap and never by itself. It needs `sessions:steps` as well as
`sessions:content`, and the machine must share steps, too.

## The agent list: `GET /api/device/v1/state` and `/events`

The list holds the device owner's deployed agents (all of them) and the agents
that joined from outside: registry records that are active, owned by exactly
this user, of origin `external-selfjoin`, `taos-internal` or `taos-native`, and
not of framework `script`. An outside agent is listed only if it posted on the
A2A bus in the last 7 days. An agent that is also deployed appears once; two
records with the same handle or name appear as the newest one. In demo mode no
outside agent is listed. The public lock screen does not list outside agents.

`status` of an outside agent comes from its newest bus message: `running` up to
15 minutes ago, `idle` up to 24 hours, `offline` after that. A deployed agent's
status is its container's, as before. An agent that only reads the bus counts
as not seen.

Order: agents with a waiting question, then `running`, then the rest by name.
At most 64 agents are listed. Above that, outside agents at the end of that
order are left out; deployed agents never are. The avatar route answers for the
outside agents' names too, for their owner only.

The bus is read at most every 10 seconds. While it cannot be read the last
known times are used; after a controller restart with the bus down, unarranged
outside agents are not listed until it answers, while outside agents the owner
has named, grouped or ordered are still listed with `status: "offline"`.

### Owner view fields and order

When the device owner has saved rows, groups or labels in `agent_view.db`:

- Each returned agent keeps `name` unchanged (so avatars and decision matching
  stay linked to it) and adds:
  - `shown_name` (string, capped at 48 chars; defaults to `name`)
  - `colour` (palette name string, or `""`)
  - `labels` (`[{"text": "<str>", "colour": "<str>"}]`)
  - `group` (`{"id", "name", "colour", "position"}` or `null`)
  - `position` (integer or `null`)
- Hidden agents (`hidden = true`) are omitted from both `/state` and `/events`.
- When at least one visible agent has a group or position set, grouped agents
  come first ordered by group position then item position, followed by
  ungrouped agents ordered by position. An agent with `attention: true` keeps
  that flag but does not jump ahead of the owner's order. Without any group or
  position set, the default order (`attention`, `running`, `name`) stays.
- An outside agent the owner has named, grouped or ordered is not dropped by
  the 7-day bus activity window; it is sent with `status: "offline"` when
  older than 7 days (or never seen).
- `MAX_AGENTS` (64) never drops an arranged agent (grouped or positioned)
  before an unarranged agent. Among unarranged agents, deployed agents are kept
  before outside agents.
- When the owner has no view rows, groups or labels, none of the new keys are
  added and the response matches the previous shape.
- `/api/device/v1/events` includes `shown_name`, `colour`, `labels`, `group`
  and `position` in its change detection so view edits emit `agent.upsert`.

## Tasks (read only)

`GET /api/device/v1/tasks` needs the `tasks:read` right; embedded devices on the
TLS listener only. The right is in no platform's default, devices paired earlier
included. The signed-in owner switches it per device with
`PUT /api/devices/{device_id}/tasks-read` `{"enabled": true}` (session cookie and
CSRF token; answer `{"device_id", "tasks_read", "scopes"}`). Without it:
`403` `{"detail": {"error": "device_scope_missing", "scope": "tasks:read"}}`.

```json
{"tasks": [
  {"id": "tsk-ab12cd", "title": "Write the release notes",
   "project_id": "prj-ef34gh", "project_name": "Website", "state": "blocked",
   "agent": "builder", "mine": false, "updated_at": 1798000000,
   "blocked_by": "Finish the page"}],
 "server_time": 1798000100, "truncated": false, "next": null}
```

- Only tasks of active projects the device's owner owns. An admin's device sees
  the admin's own projects only.
- Open tasks and those done in the last 24 h, newest change first, 50 per page.
  While `truncated` is true, ask again with `?next=<next>`. A task changed
  between two pages moves to the front and may be missed until the next refresh.
  A bad cursor is `422`.
- `title` is at most 120 characters. `state` is `todo`, `doing`, `review`,
  `blocked` or `done`; taOS has no review step for tasks yet, so `review` is not
  sent today. Cancelled tasks are left out.
- `agent` is the agent working on it or assigned to it, else `null`. Other
  people are never named.
- `mine` is true when the task is claimed by the owner, or assigned to them and
  not claimed by anyone else, and is not done.
- `blocked_by` is one short text (the blocking task's title, `parked` or
  `quarantined`) or `null`. A blocker in another project still shows the task
  as `blocked`, with `null`.
- `project_name` and `agent` are cut to 120 characters.

## Rights of a paired device

The signed-in owner sees and changes them under Cluster, Devices, or with:

- `GET /api/devices/{device_id}/rights` returns `{"device_id", "platform",
  "last_seen", "rights": [{"right", "on"}]}` for `agents:read`,
  `decisions:answer`, `sessions:read`, `sessions:content`, `sessions:steps`,
  `tasks:read` and `activity:read` (which AI models your agents use).
- `PUT /api/devices/{device_id}/rights` `{"right", "enabled"}` changes one and
  returns the same shape. An open event stream follows the change at once.
- `PUT /api/devices/{device_id}/sessions-read` and `.../tasks-read`
  `{"enabled": true|false}` switch those two rights alone.

Each change alters one right and keeps the rest, also when two arrive at once.
Session cookie and CSRF token only; the host token, agents and devices are
refused, and another person's device is `404`. `sessions:read`,
`sessions:content`, `sessions:steps`, `tasks:read` and `activity:read` are off by default.

The card that approves a pairing request says what the device will get, and
offers `sessions:read`, `sessions:content`, `tasks:read` and `activity:read`, all off.
`sessions:steps` is not offered there: it is switched on later. The answer may carry them as
`device_rights`; only the signed-in person the request was addressed to can add
them, and nothing else can be added there.

## Errors

| HTTP status | Detail | Meaning |
|---|---|---|
| 400 | `platform must be one of [...]` | Unknown or empty `platform` value. |
| 400 | `push_token is not accepted for <platform> devices` | Push token supplied for a no-push platform. |
| 403 | `{"error": "device_tls_required"}` | Embedded bearer on plain HTTP. |
| 404 | `pair request not found` | Unknown `pair_request_id`. |
| 409 | `no admin exists to approve pairing requests` | No admin user exists yet (instance not onboarded). |
| 409 | `{"error": "scan the QR code with the device first: ..."}` | Approval of an `embedded` request that has not been scanned. The Decision stays pending. |
| 409 | `{"error": "already answered or not pending"}` | Decision was already answered or is no longer pending (an expired pair request is NOT a 409: approval returns 200 and marks it expired). |
| 422 | FastAPI validation error | Missing required field (e.g. `platform`) or a body field over `max_length` (e.g. `push_token` over 4096 chars). |
| 429 | `too many pending pair requests (...)` | The pending-request cap (5) is reached. |
| 429 | `too many pair requests from this address; try again later` | More than 3 in 10 minutes from one address without a sign-in. |

Clients must match on HTTP status, not on the detail text.
