# Device API v1

Single source of truth for the firmware repo. All routes under `/api/devices`
are bearer-authenticated. The following routes are public (no bearer token):

- `POST /api/devices/pair-requests`
- `GET /api/devices/pair-requests/{pair_request_id}`

## Pairing

### POST /api/devices/pair-requests

**Scope:** public (no session or device bearer required). The opaque
`pair_request_id` is the capability; polling and the Decision use it.

**Length caps / validation:**

- `platform`: required, one of `ios`, `android`, `watchos`, `wearos`,
  `embedded`, `linux`, `windows`, `macos`. Unknown returns 400.
- `display_name`: optional, max 120 chars.
- `push_token`: optional, max 4096 chars.

**Request:**

```json
{
  "platform": "ios",
  "display_name": "My Phone",
  "push_token": "apns-token"
}
```

**Response 200:**

```json
{
  "pair_request_id": "550e8400-e29b-41d4-a716-446655440000",
  "verify_code": "123456",
  "server_cert_fingerprint": "ab:cd:ef:..."
}
```

`server_cert_fingerprint` is the SHA-256 colon-hex fingerprint of the
controller's own TLS certificate (computed over the DER encoding). It is
returned as a cross-check only: the device MUST display and pin the
fingerprint it computes from its own TLS handshake, and MUST abort with
`pair_fingerprint_mismatch` if the handshake value differs from this field.

**Error codes:**

- `400` -- invalid `platform` or request too large.
- `409` -- no admin user exists yet (instance not onboarded).
- `429` -- too many pending requests (the pending cap, 5).

### GET /api/devices/pair-requests/{pair_request_id}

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
  "status": "denied"
}
```

An expired request returns the same shape with `"status": "expired"`.

**Error codes:**

- `404` -- `pair request not found`.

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
  `quarantined`) or `null`.

## Rights of a paired device

The signed-in owner sees and changes them under Cluster, Devices, or with:

- `GET /api/devices/{device_id}/rights` returns `{"device_id", "platform",
  "last_seen", "rights": [{"right", "on"}]}` for `agents:read`,
  `decisions:answer`, `sessions:read` and `tasks:read`.
- `PUT /api/devices/{device_id}/rights` `{"right", "enabled"}` changes one and
  returns the same shape. An open event stream follows the change at once.
- `PUT /api/devices/{device_id}/sessions-read` and `.../tasks-read`
  `{"enabled": true|false}` switch those two rights alone.

Each change alters one right and keeps the rest, also when two arrive at once.
Session cookie and CSRF token only; the host token, agents and devices are
refused, and another person's device is `404`. `sessions:read` and `tasks:read`
are off by default.

The card that approves a pairing request says what the device will get, and
offers `sessions:read` and `tasks:read`, both off. The answer may carry them as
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
| 409 | `{"error": "already answered or not pending"}` | Decision was already answered or is no longer pending (an expired pair request is NOT a 409: approval returns 200 and marks it expired). |
| 422 | FastAPI validation error | Missing required field (e.g. `platform`) or a body field over `max_length` (e.g. `push_token` over 4096 chars). |
| 429 | `too many pending pair requests (...)` | The pending-request cap (5) is reached. |

Clients must match on HTTP status, not on the detail text.
