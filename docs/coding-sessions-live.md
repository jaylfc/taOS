# Coding sessions: live list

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
  20 per person. A machine name is letters, digits, space, `.`, `_`, `-`, up
  to 64 characters, and starts with a letter or digit.
- `POST /api/coding-sessions/collector/credentials/{collector_id}/approve`
  approves the machine. Until then its syncs are refused.
- `GET /api/coding-sessions/collector/credentials` returns `{"collectors":
  [{"collector_id", "machine", "status", "created_at", "last_seen_at"}]}` with
  `status` `waiting_approval`, `online` or `offline`.
  The create and approve answers also carry `server_cert_fingerprint` (the
  controller's certificate, SHA-256 colon-hex, as in device pairing) and
  `tls_port` (the TLS listener). While the secure device port is not running
  (no certificate, or another port has taken its number), create and approve
  answer 503 and change nothing.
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
| 429 | `rate_limited` | Over 600 syncs a minute for one person; `Retry-After` says when. |
| 409 | `full_list_required` | First sync, or more than 60 s of silence, or the last message was refused. |
| 413 | `payload_too_large` / `too_many_sessions` | Over 256 KB, 200 sessions, or 500 for one person across machines. |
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

One person may read the list 120 times a minute across devices (`429` with
`Retry-After`). Removing a person removes their rows and revokes their
credentials.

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

### Running the collector

One per OS user on each machine or container. It needs a tuiui that has
`tuiui ps --watch --json`, and Python with taOS installed. It does not ship or
start by itself yet.

```sh
python -m tinyagentos.session_collector \
  --controller https://CONTROLLER --credential-file ~/.config/taos/collector-credential
```

**Which server gets the credential.** A controller with its own certificate is
reached on its TLS listener and is known by that certificate. The answer that
creates or approves the collector credential carries `server_cert_fingerprint`
and `tls_port`; the collector keeps both with the credential, connects to that
port when the address names none, and accepts only that certificate. The check
is part of every connection, before anything is sent: a server with another
certificate gets nothing, and there is no unchecked fallback. Without a
fingerprint only a certificate that a public authority signed for that host name
is accepted. Redirects are never followed. Plain `http` works only to this same
machine, with `--allow-http` and no fingerprint.

**The credential file** is a regular file of the collector's OS user, mode
`600`, not a symbolic link: line 1 the credential, line 2 the fingerprint, line
3 the TLS port. When taOS sets up the collector on a machine it writes the file
with one call that replaces all of it at once, `made` being the answer that
created the credential:

```python
from tinyagentos.session_collector.credential import write_credential

write_credential(path, made["credential"],
                 made.get("server_cert_fingerprint"), made.get("tls_port"))
```

The set-up step is one command on the machine; the owner answers one question
on their taOS. Nobody edits anything, and with a publicly signed certificate
nobody copies anything either. With `--fingerprint` the certificate's
fingerprint and the device port are kept with the credential; without it (a
publicly signed certificate, such as a proxy's) only the credential is kept, and
the collector checks the certificate the usual way:

```sh
python -m tinyagentos.session_collector.ask \
  --controller https://CONTROLLER --fingerprint SHA256 \
  --credential-file ~/.config/taos/collector-credential --machine NAME
```

A controller with its own (self-signed) certificate needs `--fingerprint`, and
that one value is copied by hand. Read it on the controller itself, in its data
folder, and use the part after the `=`:

```sh
openssl x509 -in DATA_DIR/device_tls.crt -noout -fingerprint -sha256
```

Leave `--fingerprint` out only for a certificate that a public authority signed.

**A controller that moves.** `--controller-file PATH` (in place of
`--controller`) names a file holding the address, read before each message. It
needs the fingerprint and an `https` address. The file must be a regular file of
the same user, not writable by others, no symbolic link. A new address is taken
only if that server shows the pinned certificate, then gets a full list. A
missing, empty or bad file keeps the last good address and logs one line. The
collector does not discover the controller by itself yet.

`--instance DIR` (repeatable) adds further tuiui instances to the default one.
`--tuiui PATH` picks the executable.

It only watches tuiui: it never stops it or types into it. For each app with a
coding tool it sends the fields listed above and nothing else: no titles,
commands, arguments, paths, session ids or questions. Any state it does not know
is sent as `unknown`. The project is empty when the tool works in a home
directory, and the tuiui instance is sent as a digest, not as its path. A line
from tuiui that cannot be read is dropped and counted in the log. When tuiui
stops answering, or sends nothing usable for 60 s, rows stay with state
`unknown`; after 10 minutes without a usable list they are reported gone. When
the app server ends, they leave at once.

### Moving or restoring the controller

Collector credentials are in `coding_sessions.db` and paired devices with their
rights in `devices.db`, both in the data folder. A controller started on a copy
of that folder accepts the same collectors and devices. The live rows are only
the last report: they may be lost or out of date after a restore, and the next
full list from each collector rebuilds them. `POST /api/backup` does not include
either file today; copy the data folder itself.

## A machine asks to be added

`POST /api/coding-sessions/collector/requests` (no sign-in) with
`{"machine": "...", "poll_secret_sha256": "..."}` raises one Decision for the
instance admin: "Show coding sessions from <machine> on your devices?". Only a
signed-in owner can answer it; no token and no device can. The answer
`201 {request_id, expires_in, server_cert_fingerprint, tls_port}`; `503` while
the secure device port is not running; `429` after three requests in ten
minutes from one address or five open ones.

`GET /api/coding-sessions/collector/requests/{request_id}` with header
`X-Taos-Poll-Secret` answers `{"status": "pending" | "denied" | "expired" |
"replaced" | "accepted"}`, and `404` without the right secret. The first poll after Allow
also carries `credential`: it is made then, approved, and never shown again. A
machine that asks again under the same name replaces its old credential.

The machines are listed under Cluster, Devices, each with Remove.

The card names the asking address and, when a machine of that name is already
there, says that Allow replaces it. The card and its notification leave every
surface when the request is answered or runs out (checked every 10 s on the
server, also with no page open); asking again with the same machine name from the same address replaces the
older card (in one step, so two asks at once leave one; a refused ask leaves it
alone), and an Allow on an ended request answers `409`. Cluster, Devices
lists an allowed machine that has not collected yet; Remove takes it back. The
credential is handed out over https only. It is made, and the old one removed,
in one step: if that fails the next poll tries again, and a Remove made at the
same time takes effect wholly before or after it. An answer that could not be
applied at once is applied by the same check; if it still cannot be before the
request runs out, a note on the card says so. An
Allow takes the place of any other open or allowed request for that machine
name, and Remove also takes back an answered request that is still on its way (or one whose card cannot be read),
which then reads as replaced; a card still open for it is ended.
A card is retried until it has left every surface. Pairing cards and notifications that
run out are cleared by the same check.

## Containers on a paired worker

The pairing is the consent. The controller keeps a record of each container
(`app_containers`): made when taOS creates one, or by a signed-in admin for a
hand-made one with `POST /api/cluster/workers/{name}/containers`
(`{"name", "project"}`; `GET` lists, `DELETE .../{id}` gives it back). Nothing a
container says about itself adds it.

A paired worker (requests signed with its key, each with a `nonce` used once)
asks `POST /api/cluster/coding-collector/containers` which containers to serve.
The answer (`body`, `signature`, `hub_pubkey`) is signed with the controller's
hub key over `taos-collector-answer-v1\n` + body and holds the certificate
fingerprint and device port. `POST /api/cluster/coding-collector/credential`
(`{"id", "instance_uuid", "nonce", "file_sha256"}`, device port, https only)
returns `{"unchanged": true}` when the file there is the right one, else a signed
`order` (`taos-collector-order-v1\n` + order: purpose `collector-list`, worker,
pairing, project, container, uuid, uid, gid, content hash, serial, expiry) and
the file `content`.

A record holds its owner and the pairing it was made under. After a new pairing
it is suspended until an admin resumes it (`POST .../containers/{id}/resume`);
another instance of the same name suspends it too. A person switches a container
off in Cluster > Devices and it stays off until "Switch on". Revoking, blocking
or removing the worker ends its collectors. What the worker does with this is
in the next section.

A container's credential is renewed after 20 hours and is dead after 24, so a
copy of the container or of the file does not last; the old one works until the
new one is used. A new certificate or port is written to the container too. A
container that sends nothing for 10 minutes shows as "not sending" in the list.

Pair only machines you trust, on a network you trust. A paired machine passes on
the credentials of its own containers. Such a credential can only send entries
for the coding sessions list; it cannot read your sessions or type into them.
Credentials always travel encrypted. The list of container names is signed but
travels unencrypted on your network. Switching a container off works at once,
even if the machine cannot be reached. If you no longer trust a machine, remove
it in Cluster > Devices and pair it again: that ends all its credentials.

A renewed credential is taken up while the collector runs: the rows it holds and
the last good controller address stay. Switching off is possible also while a
container is set aside; only an admin can continue one.

### Places: containers where a device may start sessions

A recorded container on a paired worker is a place its owner can tick for a
device. The tick is the permission, there is no other switch. The worker's root helper
installs the program below in the container, see "The root step on a paired
worker".

- The worker's signed list has a second field, `files`: the containers whose
  start credential it looks after, with their `purposes` (`session-start`).
  A container missing there means "nothing to do", never "remove the file".
- `POST /api/cluster/session-place/credential` (https, signed by the worker,
  body as for the collector's credential, optionally `helper_version`) returns
  a signed `put` order with purpose `session-start`. The file has five lines:
  credential (`taosplc_...`), certificate fingerprint, port, place id, owner.
  It is renewed after 20 hours; after 24 it fetches End orders only.
- `POST /api/session-place/v1/next` (https, the place's credential, body
  `{"running": [ids]}`, optionally `version` and `ended`) waits up to 25 seconds and returns
  `{order, signature}` or 204. A newer poll of the same place ends the older
  one with 409. `ended` is `[{"id", "why"}]`, sessions the place ended without an
  order: `refused`, `other-owner` or `unused`, or that went with a restart of the
  person's `services` or of the `machine`. The owner reads the reason. A 200
  or 204 confirms them.
- `POST /api/session-place/v1/answer` with `{"id", "answer"}`: 200, or 404 when
  there is no such order, so that repeating it is of no use.
- 401 with exactly `{"error": "place_dropped"}` means this credential will never
  work again. Any other answer, another 401 too, says nothing about the place.

What a credential may still do, the first that is so:

| What is so | What happens |
|---|---|
| another instance, set aside, given back, worker paired again or removed | stops working at once |
| the owner was removed | one last End all, then it stops working |
| the owner is not in the accounts, or they cannot be read | nothing new: no starts and no new Ends |
| no tick left, list switched off, owner of a taken-over container no longer an admin | sessions without checks are ended, others run on and can be ended; it stops working when none is left |
| none of these | everything |

`GET /api/devices/{id}/session-places` and the device's own list give each place
a `state`: `ready` (polled within 60 seconds), `setting-up`, `no-room` (too
many containers on that worker for one list), `root-step` (the worker is there
but does not ask for places: run the root step again), `setup-refused` (the
container lacks something, named in `missing`), `offline`, `off` or `not-ticked`.
Ordering at one that is not `ready` gives 409 with that `state` and, as `error`, a sentence for the device.

Switching off a container's list
(`DELETE /api/coding-sessions/collector/credentials/{id}`) gives 409
`sessions_would_end` with their number in `ending` while sessions without checks
run there. Send it again with `?ending=<number>` to agree; if there are more by
then, it asks again.

### The program at a place

`python3 scripts/build_session_start.py OUT` builds `taos-session-start.pyz`: one
file for the system's own Python, always the same bytes for the same source. It
runs as the person, from a system unit with `KillMode=process`, so that sessions
outlive it, and needs openssl 3 and tuiui. It reads:

| File | Whose | What |
|---|---|---|
| `/etc/taos/session-start/place.json` | root | the person's home and the roots a device may choose from |
| `/etc/taos/session-start/hub.pub` | root | the hub key that signs every order |
| `~/.config/taos/session-start-credential` | the person | the five lines above |
| `/etc/taos/session-start/controller` | root | the controller's `https` address, one line, read for each connection; the port of the credential file is used when it names none. Who answers there is decided by the certificate |

- Ends are carried out apart from starts, so they never wait behind one, and an
  End that comes right behind its start still ends it. Answers are repeated until
  the controller has them.
- After ten minutes of `place_dropped`, or ten minutes without a usable credential
  file, it ends the sessions without checks. A missing address is no answer. Anything else, also no answer at all, ends
  nothing. A new credential file is used within seconds.
- When the place or owner in the file is another one, or it cannot tell under
  whom its sessions were started, it ends all of them before it asks for orders.
- When tuiui's server does not run, it runs `tuiui start` in the person's own
  systemd. That would also open their saved seats and the `apps` of tuiui's
  `config.toml`. So with an enabled seat or an entry in `apps`, or when either
  cannot be read, it does not, and the start fails with a reason.
- Only one is meant to run at a time for a person. One that finds another waits
  ten seconds, then goes on, and answers "unknown" where the other may know more.
- Restarting the person's own systemd (`user@UID.service`) ends the sessions and
  tuiui's server. The program goes on and reports that they are gone.

A session runs as the same person and can change the credential file, or stop
the program, or read the credential and answer in its place. That gains it no
start, but it can keep an End from arriving or say "ended" when it did not. What
the page shows then is not certain. Stopping the container is the sure way.

## The root step on a paired worker

A worker installed to run as `taos` cannot reach the containers beside it. One
small root-owned program closes that gap, and is installed once per worker by
someone with root (a lead or an agent, not the person using taOS). On a worker
that joined in place, first update its code to this release and restart its
service: the loop that uses the program only exists in the new code.

    install-collector-helper.sh --hub-key HEX --worker NAME \
      --source FILE_OR_URL --program FILE_OR_URL

`HEX` is the controller's hub public key and `NAME` the worker's paired name.
Read the key on the controller itself, never from the worker or from an answer
over plain HTTP. It is the `signing_public` value in `hub/identity.json` under
the controller's data folder:

    python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["signing_public"])' DATA/hub/identity.json

(that file also holds private keys: print that one value and nothing else).
Take the script, `taos-collector-helper.py` and `taos-session-start.pyz` (built
by `scripts/build_session_start.py`) from the release, never from the
worker's own checkout: the script installs both only if their checksums
match. `--remove` takes it out again. Updating the worker never replaces the
helper.

The worker's user may run it through sudo for four things only, and it believes
only what the controller signed with its hub key:

- `state`: for a container in the controller's list, its instance uuid and the
  checksum of its credential file.
- `put`: write one credential file, as the container's own user, into the
  recorded container. An order works once, expires after five minutes and is
  refused if the container was re-made.
- `setup`: install the program that starts sessions in a ticked container, as
  root inside it: the program, the hub key, `place.json`, the controller's address
  and a system unit, and let the person's services run without a login (linger).
  taOS orders it at most once an hour for a container.
- `address`: write a new address of the controller there.

`setup` needs in the container: systemd, Python 3.11 or newer, OpenSSL 3, tuiui,
the recorded user with a home folder, and folders below `/opt/taos` and
`/etc/taos` that only root can write. If one of these is missing, no file is written
and the page names it. If only the last step fails, because the service does not
start, the files are there. A setup that did not get to its end is done again, at
the earliest ten minutes later. Linger may be on after a setup that failed. When a
container is not ticked any more, or after `--remove`, the program, its unit and
linger stay in the container; without a credential file the program starts nothing.
A new version of the program needs the root step again on
each worker. Where the person has sudo in the container, files of root protect
nothing there.

The worker must reach the controller at an address its containers can reach too,
not at `localhost`. What stands in the way of starting sessions is in
`session-places-status.json` in the worker's state folder.

The root-owned key is what the worker trusts for this, so it needs no pairing
pin and no extra Python package. A pin it does hold must match the key.

Every minute the worker asks which containers it serves and repairs any whose
file is missing or stale, so a restart, a lost file or a restored snapshot of a
recorded container needs nothing by hand. A copied container brings the
credential file with it: before its collector starts, record the copy or delete
`~/.config/taos/collector-credential` in it. What it cannot do, and why, is in
`collector-status.json` in the worker's state folder and in its log. After a
failed write it waits longer before trying that container again, up to 15
minutes.
