# Coding sessions: live list

The CLI coding sessions running on a person's own machines, read only. A
collector on each machine reports them; a paired device lists them. No answers
and no control. The text of a session is read only where the machine and the
device were both allowed to (see "The text of a session"). Separate from `/api/coding-sessions`, which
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
the two for session text below, and no other. Owner and machine name come from the credential.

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
- `answers` (optional): which model answered in the session, helpers included, the newest six:
  `[{"model": "claude-opus-5-6", "at": "2026-12-22T10:04:12.345Z"}]`. Shown to devices as sparks by
  `GET /api/device/v1/activity`, kept in memory only.
- `activity`, `activity_since` (optional, only for a row that works): one word of the list
  below, never text of the session. Another word is dropped, the row stays. The answer to a
  sync names the optional fields this controller takes (`"takes": ["activity", "answers"]`); a collector
  sends them only then, because an older controller refuses a field it does not know.
- `limits` (optional, next to `sessions`): how much of each AI plan is used, see
  [AI limits](#ai-limits-how-much-of-each-plan-is-left). `takes` names `"limits"` only while the
  owner's switch is on.
- `state_since` is UTC as ISO 8601 with a zone, or `null`. `0` is read as
  `null`. Any other number is refused: convert milliseconds first. A time in the
  future is cut to the controller's now.
- `tool_pid` and `tool_started` (numbers, optional) are stored for a later
  control step and never returned. When they change under the same `id`
  (another tool started in the same shell) the row and its `id` stay, and
  `state_since` is taken from the new message.
- Any other field is refused. Nothing of a refused message is stored, and the
  error names the field, not its value. Inside `limits` nothing is ever refused:
  what is wrong there is dropped on its own.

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
   "agent_id": null, "agents": [], "online": true,
   "activity": "command", "activity_since": "2026-12-22T10:04:10Z"}],
 "cursor": "1798000000123"}
```

- `id` is made by taOS, stays while the app runs and is never reused.
- `tool`: show an unknown name as it is. `state`: treat an unknown value as
  `unknown`. `project` and `state_since` may be `null`.
- `activity`: what a working session does now: `command`, `edit`, `read`, `web`, `helper`,
  `tool` (any other), `thinking` or `compacting` (not sent by any collector yet). `null` when
  it does not work, its machine is silent, or nothing is known. `activity_since` may be `null`.
- `agents`: the ids of the agents that run on this session's machine, as their owner or taOS
  said (below). `agent_id`: the one agent whose session this is, set only where one agent and
  one session are left; with several nobody guesses, and it is `null`. The same ids stand in
  `ids` of an agent in `/api/device/v1/state`, which also has `last_seen`: when an agent from
  outside last posted, or `null`.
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

### The text of a session

Two switches, both off until somebody turns them on: the device needs the right
`sessions:content` (separate from `sessions:read`; its owner switches it under
Cluster, Devices, or with `PUT /api/devices/{device_id}/rights`), and the
machine's collector must have been started with `--session-text`. On
a machine that a person joined, the controller cannot switch the second one on.
A collector in a container needs `--session-text` too, but there it is no
protection against taOS, which has root in the containers it manages. A
collector without the switch never asks for work, so its sessions answer `504`.

`GET /api/device/v1/coding-sessions/{id}/messages`, optionally with `before` or
`after` (not both), answers one page, oldest entry first:

```json
{"entries": [
   {"id": "5120.0", "kind": "user", "text": "Fix the door", "at": "2026-12-23T15:00:00+00:00"},
   {"id": "5377.0", "kind": "agent", "text": "On it."},
   {"id": "5377.1", "kind": "tool", "tool": "Bash", "title": "Open the door", "call": "t1", "ok": true}],
 "older": "1f3a-5120", "newest": "1f3a-9001", "gap": false, "finished": {}, "left_out": 0}
```

- `older` as `before` gives the page before this one; `null` is the beginning.
- `newest` as `after` gives only what has come since. `gap` true: more came than
  fits, the rest is behind `older`.
- `kind` is `user` (typed by a person), `agent`, `tool` or `note`. `cut` marks a
  text that was longer than 4 KB. `ok` is missing while a tool still runs;
  `finished` tells how calls of earlier pages ended.
- `left_out` counts entries of a kind the reader does not know, and messages of
  an older Claude Code that did not mark who wrote them.
- The rest of a text that was cut cannot be asked for yet.
- At most 40 entries, 40 names in `finished` and 32 KB for the whole page. More
  calls ended than fit: `gap` is true and the rest is behind `older`. The places are opaque: nothing in them names a file.

What a page never contains: the arguments of a tool call (so its command and paths), its
output, the contents of files, thinking, and the tool's own session id. Mail from
other agents, notes of the program and summaries are not shown as typed. **What a
person typed, what an agent wrote and the description it gave a tool call are sent
as they are. They can contain a path, a command or a password: no filter finds that.**

| Status | `error` | Meaning |
|---|---|---|
| 403 | `device_scope_missing` | The device has no `sessions:content`. |
| 404 | `not_found` | Not a session of this person. |
| 409 | `moved` | The place is gone; ask again without one. |
| 409 | `cannot_show` | No reader for this tool, or no file. Claude Code and Antigravity so far. |
| 429 | `rate_limited` | Over 240 pages a minute for one person. |
| 409 | `not_shared` | A step was asked for and this machine does not share steps. |
| 504 | `not_reachable` | No answer within 2 s, or the machine does not share text. |

Pages pass through the controller's memory only: not stored, not logged,
`Cache-Control: no-store`. The collector keeps a request open at
`POST /api/coding-sessions/collector/pages/next` (10 s; `{"ask": null}` or the
key of an app and a place) and answers with
`POST /api/coding-sessions/collector/pages/answer`. Both check the collector
credential like the sync, and only the collector asked can answer.

#### One step, when a person taps it

`GET /api/device/v1/coding-sessions/{id}/step?at=1f3a-5377.1` answers what one
`tool` entry ran and what came back. `at` is the part of `newest` up to and
including its `-`, followed by the entry's `id`. It needs a right of its own,
`sessions:steps`, off for every device, and counts only together with
`sessions:content`: without either of the two the answer is `403`. The machine has a
switch of its own too, `--session-steps` (it includes `--session-text`), also off.
With `--session-text` alone the answer is `409` `not_shared`. With neither switch the
machine takes no such questions at all and the answer is `504` `not_reachable`, as in
the table above.

```json
{"command": "make door", "command_cut": false, "output": "ok", "output_end": null, "left_out": 0, "unread": false}
```

- `command` is the command of `Bash`; of other tools their arguments, one in a
  line. At most 6 KB.
- `output` null: the step has not ended, or its end stands more than 16 MB
  further on. Up to 12 KB come whole; of more, the first 4 KB in `output` and
  the last 8 KB in `output_end`, with `left_out` bytes between them.
- A picture is only named, as `(image)`.
- `unread` true: `output` is null, but not all that stands after the call was read:
  a line was too long (over 4 MB), or more than 16 MB follow. The result may be
  there, so it is not the same as a step that has not ended. false otherwise. A collector from before does not send it;
  it is then taken as false.
- **Commands and output often contain passwords, and nothing is removed.**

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
commands, arguments, paths, session ids or questions. For `activity` it reads the end
of the tool's own session file, also without `--session-text`. Only the word from the
list and the time it began leave the machine, never text of the session.
It also follows what is added to that
file and to those of its helpers for the name of the model and the time of each answer.
`--no-activity` switches this off; the file is then not read for it. With `--session-text` it
also answers for pages of session text, and with `--session-steps` for the command
and output of one step, as described above. Any state it does not know
is sent as `unknown`. With the owner's [AI limits](#ai-limits-how-much-of-each-plan-is-left) switch
on, the collector also changes the status line of the coding tools. The project is empty when the tool works in a home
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

## AI limits: how much of each plan is left

The controller keeps what the collectors report about the usage limits of a person's AI plans and
shows it to that person. It holds numbers only: no sign-in token, account, path or model, and
nothing is asked of the maker of a tool. It is **off** until the person switches it on.

**Switch and reading** (no agent identity can use either):

- `PUT /api/ai-limits/switch` with `{"on": true}` or `false`. Signed-in person (session cookie and
  `X-CSRF-Token`); any other field is refused. Off removes the stored readings at once.
- `GET /api/ai-limits`: the same callers as `GET /api/agents/working`, own plans only (an admin's
  too), `Cache-Control: no-store`.

```json
{"on": true, "plans": [
  {"tool": "claude", "bucket": "main", "name": "Claude", "left_percent": 63,
   "window": "week", "resets_at": 1798941600, "seen_at": 1798460000,
   "windows": [{"kind": "5h", "left_percent": 88, "resets_at": 1798470600},
               {"kind": "week", "left_percent": 63, "resets_at": 1798941600}]}
]}
```

`left_percent`, `window`, `resets_at` and `seen_at` are those of the window with the least left,
rounded down. `seen_at` is when the controller first took that value. Order: Claude, Codex,
Antigravity, then bucket `main`, `gemini`, `other`. No plan known: an empty list.

**In the sync message**, at most 16 entries are looked at:

```json
"limits": [{"tool": "claude", "bucket": "main", "windows": [
  {"kind": "5h", "used": 12, "resets_at": 1798470600},
  {"kind": "week", "used": 37.0, "resets_at": 1798941600}]}]
```

`tool` is `claude`, `codex` or `antigravity`; `bucket` `main`, `gemini` or `other`; `kind` `5h` or
`week`, one of each per entry. `used` is a number, held to 0 to 100. `resets_at` is in epoch
seconds, at most 8 days ahead. A bad entry or window is dropped on its own. No `limits`, an empty
list or anything that is no list changes nothing.

**Which reading counts.** Of one plan and window the newest reset marks the current window.
Readings that reset at most 5 minutes before it belong to that window and the highest use among
them counts; anything older does not. The window then lasts until the newest of those resets. A
window that has run out only counts when no other reading of that window is still running. The same
rule holds for the entries of one message and for readings sent one after another: what is stored
are the readings that can still count, never an answer made from them. At most 16 are kept for one
machine, plan and window; past that the two with the closest resets count as one, with the higher
use and the later reset. An entry
whose weekly reset is more than 5 minutes behind the newest week, sent or stored, is left out whole. Two machines of one person whose weekly resets are at most 5 minutes
apart are one plan; further apart, two. Without a weekly window each machine is its own plan. A
later weekly reset from one machine replaces that machine's earlier reading, both windows; an
earlier one arriving after it is ignored. A window whose reset has passed is not shown; when the
week has passed, the whole plan is gone until the next reading.

Readings are removed with the machine's credential, with the person, by switching off, and 8 days
after their reset. A session that ends keeps its reading.

**Limits of this.** It moves only while a session of the tool gives answers. Two accounts of one
tool on one machine show as one plan, and so do two accounts whose weeks reset within 5 minutes of
each other.

### How the collector reads them

The numbers come from the JSON that Claude Code and Antigravity CLI give their own
[status line command](https://code.claude.com/docs/en/statusline)
([Antigravity](https://antigravity.google/docs/cli/statusline)). The collector sets everything up by
itself, and only after an accepted sync answer whose `takes` names `limits`. No answer, an error or a
restart changes nothing on disk.

- It copies `limits_line.py` to `~/.local/share/taos/ai-limits/` and sets `statusLine` in
  `~/.claude/settings.json` or `~/.gemini/antigravity-cli/settings.json`, where that tool is
  installed. No other key changes, the file keeps its mode, and it is written through a temporary
  file. To write Claude Code's file it takes the lock Claude Code takes (`settings.json.lock`; one older
  than a minute is taken as left behind). On Linux the new file is swapped in, so that an edit made at
  that very moment is seen and put back. A missing file is made only if nobody else made it meanwhile.
  Where no swap is possible (macOS, some file systems) the old file is moved aside
  (`settings.json.taos-moved`) and the new one linked into its place, so for that instant there is no
  `settings.json`; a collector stopped right then puts the file back at its next try. A file system that
  has no hard links either is left unchanged, and no missing file is made on one. When the file was
  changed meanwhile it is read once more, else tried again at the next answer. Of two collectors for one
  home, one writes and the other tries again later.
- `settings.json.taos-kept-<number>` beside a settings file is a copy the collector did not want to
  remove: what it replaced without a swap (one at each change), or an edit that landed while it was
  writing. The log names it. Compare it with `settings.json`, take over what you miss, then delete it;
  the collector never does. An edit written through a file handle held open across the swap itself can
  still be lost on Linux.
- A status line you had is kept whole in `before-claude.json` / `before-antigravity.json` beside the
  script, and is run by ours with the same input; its output and exit code are passed on. Antigravity
  keeps your `stack_with_default`; with no status line of yours it is set to `true`.
- A file that is not valid JSON, is a symbolic link or belongs to another user is left alone and
  named once in the collector's log.
- Switched off, your old value comes back, only if the command is still exactly ours; then our files
  go. Of the other fields only those we set, and that are still as we set them, are put back: your
  own edits stay, except that in Claude Code's file a `statusLine` is not left without a command
  where there was none before (Claude Code would ignore the whole file). If you changed the command it stays. If a script of yours calls ours, the script
  and ours stay. Before rolling a collector back, switch off and keep it running until this is done.
- The command keeps, per session, `~/.local/state/taos/ai-limits/<tool>-<hash>.json` (mode 600,
  folder 700): tool, windows and time. No path, model, e-mail or session id, no network.
- The collector sends the readings with a full list and when they changed: one entry per tool and
  bucket, more only where several readings of a window still count, by the rule above. It sends at
  most 16; a plan that does not fit goes as one entry with the highest use and the newest reset
  (two, one for each window, where a 5-hour reading came without a weekly one). A 5-hour reading
  whose session reported no week is never sent with one. A window that resets more than 8 days ahead is left out on its own. It removes readings
  whose windows have all passed or that are older than 8 days; of the rest, the newest 500 files
  count. An answer of 400 or 422 to a message with `limits` is followed by one full list without
  them (a controller set back to an older version).
- Needs `python3` on the `PATH` the tool runs its status line with.

A project folder with its own status line hides ours there, the tool's setting that disables hooks
switches it off, and print mode (`claude -p`) has no status line. The numbers move only while a
session gives answers.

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

## The root step on a paired worker

A worker installed to run as `taos` cannot reach the containers beside it. One
small root-owned program closes that gap, and is installed once per worker by
someone with root (a lead or an agent, not the person using taOS). On a worker
that joined in place, first update its code to this release and restart its
service: the loop that uses the program only exists in the new code.

    install-collector-helper.sh --hub-key HEX --worker NAME --source FILE_OR_URL

`HEX` is the controller's hub public key and `NAME` the worker's paired name.
Read the key on the controller itself, never from the worker or from an answer
over plain HTTP. It is the `signing_public` value in `hub/identity.json` under
the controller's data folder:

    python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["signing_public"])' DATA/hub/identity.json

(that file also holds private keys: print that one value and nothing else).
Take the script and `taos-collector-helper.py` from the release, never from the
worker's own checkout: the script installs the helper only if its checksum
matches. `--remove` takes it out again. Updating the worker never replaces the
helper.

The worker's user may run it through sudo for two things only, and it believes
only what the controller signed with its hub key:

- `state`: for a container in the controller's list, its instance uuid and the
  checksum of its credential file.
- `put`: write one credential file, as the container's own user, into the
  recorded container. An order works once, expires after five minutes and is
  refused if the container was re-made.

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

## Which machine an agent runs on

A device can show an agent's own live session once taOS knows where the agent runs. Nothing
that a machine or an agent sends sets this, and equal names mean nothing. It is written by

- taOS, when it makes a container for an agent (`/api/containers/requests/{id}/provision`);
- taOS on the command line, for a managed container made earlier:
  `python -m tinyagentos.coding_live.link_agent --data-dir DIR [--project NAME] AGENT_ID CONTAINER_ID`.
  Agent and container must have the same owner;
- the signed-in owner: `GET /api/coding-sessions/collector/agent-links` lists their agents and
  machines, `PUT .../agent-links/{agent id}` with `container_id`, or `machine` for a joined
  machine, or neither for "no machine".

Several agents can share one machine. A link may then also have a `project`: the exact
`project` of the session's row, the name of the folder the tool works in. Empty is the whole
machine. `places` in the answer has `projects` to choose from where more than one session runs.
The machine reports the project, so it only narrows a link that the owner or taOS set and never
makes one. It keeps the agents on one machine apart; it proves nothing, because whoever controls
the machine controls all its rows. A session belongs to the project it began in (none, when that was a home folder): when it goes to
the folder of another agent, it is in `agents` for both and `agent_id` is null, so an agent's page
never moves to another session by itself. It is the same session while its tool, process and start
time are the same.

The link of a new container is there at once, a session only when that container sends its list.
On the controller itself that needs an owner in the container's record. Until then "Agents run on"
shows "A machine that sends nothing now", and the link counts as soon as the list comes.

What the owner said stays: taOS never sets a link again that its owner changed or removed.
A link counts only while agent, machine and link have the same owner, the agent is active and
the machine's credential is valid. It opens nothing: a device still needs `sessions:read` for
the list and `sessions:content` for the text. A joined machine that its owner removes takes
its links along.
