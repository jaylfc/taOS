# taOS native client

A Cargo workspace for the native (Rust) side of taOS. It holds seven crates.

| Crate | What it is |
|---|---|
| `taos-client` | The shared, GUI-toolkit-independent client for the Python controller: REST, SSE, session sign-in. Every native app and the native shell use it. |
| `taos-client-ffi` | A small C ABI over `taos-client` (header `taos-client-ffi/include/taos_client.h`) for the Qt layer. Its Tokio runtime uses one worker thread per process. |
| `input` | The input engine: a phone on the home network becomes the desktop's trackpad and keyboard. See [`input/README.md`](input/README.md). |
| `cast` | Casts the desktop to a TV (AirPlay through tvpipe) and always puts the monitor back. See [`cast/README.md`](cast/README.md). |
| `stream` | The desktop streaming engine: a phone-sized virtual output as H.264 plus Opus over WebRTC, paired with input's device keys, always restored. See [`stream/README.md`](stream/README.md). Built with `--features media` (needs the GStreamer development packages). |
| `mesh` | The mesh radio engine: Meshtastic and MeshCore drivers, radio identities, grants, local API and CLI. |
| `firmware` | Firmware library and guarded flasher for the mesh boards. See [`firmware/README.md`](firmware/README.md). |

The Qt (QML + C++) layer on top is in [`qt/`](qt/README.md); the fake controller
the tests use is `testing/fake_controller.py`.

Licence: AGPL-3.0-or-later like the rest of the repository, see [`LICENSE.md`](LICENSE.md); third-party
material is listed in [`THIRD-PARTY.md`](THIRD-PARTY.md).

Minimum Rust version: **1.85** (Debian 13's `rustc`). Dependency versions are
resolved with the MSRV-aware resolver, so `Cargo.lock` is committed and builds
on 1.85. `taos-client` uses no `unsafe` (the only `unsafe` is the C boundary in `taos-client-ffi`); TLS is rustls (no OpenSSL).

```text
native/check.sh        # fmt, clippy -D warnings, tests, and a 1.85 build
cargo run --example smoke   # real controller, see below
```

## Using `taos-client`

```rust
use taos_client::{Client, Error};

# async fn demo() -> Result<(), Error> {
let client = Client::with_base_url("http://127.0.0.1:6969")?;   // default is that URL
client.login(Some("alex"), "password", Some(true)).await?;       // sets the session cookies
let me = client.me().await?;

let unread = client.notifications().list(true).await?;
let ws = client.files().list(&taos_client::files::Location::Workspace, "").await?;
# Ok(()) }
```

Domains: `client.notifications()`, `.decisions()`, `.files()`, `.models()`,
`.providers()` (AI providers and their keys), `.dashboard()`. Each method's doc comment names the route it calls. Live
updates are in `taos_client::events` (`os_events`, `event_stream`, the
generic `Client::sse`, and `PollWhileVisible`).

The chat socket follows the controller's scheme: an `http` controller gets
`ws://`, and an `https` controller gets `wss://` over rustls with the
`webpki-roots` trust store, the same one the REST calls use. A bad certificate
(wrong CA, wrong name) is a fatal `Protocol` error with no fallback or
downgrade to `ws://`, and there is no private-CA support yet.

### Providers and keys

`client.providers()` lists, tests, adds, changes (always in place), removes, starts and stops providers, and saves,
replaces and deletes the secrets that hold their keys. It works against a controller at `v1.0.0-beta.59` and newer:
`models_seeded` and `models_source` are optional. A key is write only. It is never read back, the inline `api_key` the
controller sends to admins is not modelled, and when saving a key is refused the error keeps its kind and status but
none of the controller's text, because that text may quote the request. `test`, `start` and `stop` wait up to three
minutes, since a program may have to start or drain; a timeout there does not say it failed.

### Sessions

* The sign-in form (`Taos.Apps` `SignInForm`, and Activity's own `SignIn`) holds nothing of the last person: the
  password leaves the field as it is sent, and both fields are empty after a sign-in, when the session ends for any
  reason, and when the form is put away. A new form that takes a password does the same.
* Sign-in is the web UI's cookie path: `POST /auth/login` (JSON) sets
  `taos_session` and `csrf_token`. The client keeps them in a private jar and
  copies `csrf_token` into `X-CSRF-Token` on every POST, PUT, PATCH and
  DELETE, never on GET. A CSRF rejection (the server re-issues a bound cookie
  on the rejecting response) is retried once automatically.
* The controller binds a session to a hash of the `User-Agent` it was created
  with (`AuthManager.create_session` and `validate_session` in
  `tinyagentos/auth.py`). The client therefore sends one constant string,
  `taOS-native/<crate version>`, on every request, streams included.
* `Client::export_session()` returns an opaque, serialisable `Session` and
  `Client::with_session(session)` restores it. Put it in the OS keyring; the
  crate never writes a file. The snapshot records the User-Agent it was
  created with and the restored client keeps sending it, so a session survives
  an upgrade of this crate even though the default string carries the crate
  version. The serialised form contains the live session token: treat it like a
  password.
* `Debug` for `Client`, `Session` and the cookie jar prints `<redacted>` for
  every secret. Passwords are never stored.
* `pin_login` (`POST /auth/pin-login`) sends no console header: that route
  gates only on `is_console_origin` (a loopback peer and no forwarding
  header), unlike the other `/auth/lock-*` posts, which also need
  `X-taOS-Console` (`_lock_post_refusal`). The server accepts a PIN only from
  the device's own screen.

### Errors

One `Error` enum. A 401 anywhere is `Error::Unauthenticated` (`is_unauthenticated()`),
so a UI can drop to the lock screen. 403 is `Forbidden { csrf }`, then
`NotFound`, `Conflict { details }` (the body's other keys, such as which field was taken and free values for it;
Qt reads them with `Error::fields()`), `RateLimited { retry_after }`, `Validation { fields }`
(422), `BadRequest`, `Http { status }` (other 4xx, for example 410), `Server`
(5xx), `Transport`, and `Decode { path, body }` with a truncated body. The
controller mixes `{"detail": ...}` and `{"error": ...}` (and OpenAI-shaped
`{"error": {"message": ...}}` on the LLM gateway); all of them end up in the
variant's `message`, so show it verbatim.

Response types are hand-written because the controller declares almost no
response models. Unknown fields are ignored, optional fields default, and
every enum keeps unknown values in an `Unknown(String)` variant.

### Streams and polling

`Client::sse` is a generic Server-Sent Events stream with reconnect (backoff
500 ms doubling to a 30 s cap, with jitter), `Last-Event-ID` resume when the
server sends ids, an optional idle timeout (default 60 s, which suits the streams that send a
10 s keepalive; the file watch routes send no keepalive, so `Files::watch`
turns it off), and cancellation on drop. Transient trouble
shows up as an `Err` item (`Disconnected`, `Transport`, `Server`) while it
keeps reconnecting, which is what a "paused" banner needs; fatal errors (401,
403, 404 and other 4xx) are yielded once and end the stream. Typed wrappers:
`os_events`, `event_stream`, `Files::watch`, `Dashboard::model_activity_stream`.

`PollWhileVisible::spawn(period, visible, action)` runs `action` immediately,
then `period` after each run finishes (never overlapping). `set_visible(false)`
pauses it; `set_visible(true)` fires immediately. `poll_now()` is the manual
refresh. Dropping it stops it.

Streams and pollers spawn Tokio tasks, so create them inside a Tokio runtime.
WebSocket chat is not part of this version (`taos_client::chat` is a stub).

### Driving it from a GTK or Qt event loop

The client is async on Tokio; the toolkit keeps its own loop. Own one runtime
on a worker thread and send results back to the UI thread:

```rust
// Once, at startup. Keep `rt` alive for the life of the app.
let rt = tokio::runtime::Builder::new_multi_thread().enable_all().build()?;
let client = taos_client::Client::new()?;                     // clone freely, it is an Arc
let (tx, rx) = async_channel::unbounded();                    // or std mpsc / a Qt signal
// GTK: marshal onto the default main context
glib::MainContext::default().spawn_local(async move { while let Ok(msg) = rx.recv().await { update_ui(msg); } });
// Qt: emit a queued signal (or QMetaObject::invokeMethod with Qt::QueuedConnection) from the closure instead.
let c = client.clone();
rt.spawn(async move { let _ = tx.send(c.notifications().list(true).await).await; });  // never block the UI thread
let _guard = rt.enter();   // lets you call os_events(), PollWhileVisible::spawn() from UI code
```

`async_channel` and `glib` are shown for illustration; the crate has no toolkit
dependency. Results are plain owned values and streams are `Send`.

## Manual smoke run

`examples/smoke.rs` signs in to a real controller and prints the user, the
unread count and three file locations. It is not run by CI.

```text
TAOS_URL=http://127.0.0.1:6969 TAOS_USER=alex TAOS_PASS=... cargo run --example smoke
```

## Tests

`cargo test` runs offline against a wiremock fake controller. Fixtures under
`taos-client/tests/fixtures/` are built from the response shapes in the
controller source (`tinyagentos/routes/*.py`), including the places where the
source and the port specs disagree.

## Messages: history and the reader's place across a reload

A reload (reconnect or refresh) fetches the newest page of 50. Every reconnect
reloads the open conversation, also an empty one and one whose first page was
still on its way (the unread count is then asked again, so the "New" line counts
what was missed).

What reaches the conversation while a page is on its way is newer than the page
and is applied on top of it (`apps/messages/chathistory.cpp`): live messages,
own sends that were confirmed, edits, state changes, deletions, reactions and
the text streamed so far.

Older pages already shown are kept only when the newest page's oldest message is
on screen and did not arrive after the socket dropped; otherwise the history
restarts from the page. One case can still leave a gap: messages are lost
without the client noticing that the socket was down, and the one message that
did reach the screen afterwards turns out to be exactly the oldest of the newest
page (for example one gets through and exactly 49 more are lost). The lost ones
then stay missing until the conversation is opened again.

A kept history is updated row by row (`messagemerge.cpp`), not by resetting the
model, so the view stays on the message being read, or at the end if the reader
was there. Kept older rows are not refetched: edits and deletions made while
offline show there only after the conversation is opened again.

The view follows the newest message after a load until row heights stop
changing (`Conversation.qml`). Its own scrolling never counts as the reader
leaving the end. Covered by `apps_tst_history`, `apps_tst_inflight` and
`apps_tst_scroll`.

## Messages: the new look -- the engine

The engine half of the new Messages look lives in C++ only (no QML yet; three cards wait for it):

* `chatlogic` gained `sectionLabel` ("Agents-DMs" → "Agents", "Channels" → "Groups", "Direct Messages" → "People") and `whenText` ("now" under a minute, also in the future, "N min" under an hour, "N h" under a day, "N d" under a week, then "12 Nov"). `sectionOrder` now lists Agents-DMs, Channels, Direct Messages, Remote, so the sidebar shows agents and DMs first.
* `ChannelModel` gained `sectionLabel`, `whenText` and `lastLine` roles (`refreshTimes` re-emits `whenText` for every row), and the engine fills `ChannelRow::lastLine`: "You: " for one's own previews, "Name: " in topics and groups, the plain preview otherwise, empty when there is none.
* `ChatEngine` gained `filter` (the channel list holds only matching names, no section heads, closed sections included; the switcher and open-by-id still see everything), `searchPeople` (channels plus agents with no two-person DM), `startDm` (open the existing DM or POST a new one), `selectedSection`, `stateFile` with `defaultStateFile` (closed sections survive a restart through `QSettings`, an empty file reads and writes nothing), and `updateTyping` names agents by their display name ("Alpha is using a tool", no "@").
* `MessageModel` gained `groupEnd`, true when the next row starts a run or there is no next row; `GroupStartRole` and `GroupEndRole` are always sent together.

Covered by `apps_tst_people` (with `apps_tst_messages` corrected for the new section order).

## Channels

The native Channels app (`apps/channels`, `taos-channels`) is where an agent's channels are looked after. Its engine (`ChannelsEngine`) holds the rows, the form of each kind and every change. A token typed there is saved as a secret and the channel holds its name; no secret value goes back to the window. `apps/PARITY-channels.md` lists what it matches and what the controller does not do.

Tests: `ctest -R channels`, against `apps/channels/tests/fake_channels_controller.py`; pictures: `apps/channels/tests/shots.sh <build> <out>`.

A channel's page shows the values of the plain text and number fields its kind declares. A webhook
address, a secret nobody may name and any key the kind does not declare are only said to be set.

Each channel has one of four states (`stateKey`: `on`, `off`, `attention`, `unknown`), drawn as an icon beside its
word. The controller lists the connectors it runs and nothing more, so no state says that a channel works; without
that list the state is `unknown`. `kinds.js` holds the picture of each kind; a kind it does not know gets a plug.
`NoChannel.qml` is what stands where a channel would (loading, could not be read, none yet, nothing found, none
chosen): on the right in a wide window, in place of the list in a narrow one.

A field that is or can hold a secret (`hidden` in `form()`) is a password field. The sheets are emptied when they
close, and they close on saving, on signing out and with the window. `tests/tst_channels_secrets.cpp` holds that,
and reads all the program writes to stdout and stderr for the token.

## Agents: the window

`native/apps/agents` is a face over the `AgentDirectory` engine (`src/agentdirectory.*`), built from the shared
`Taos.Apps` parts. `AgentSide.qml` holds the search box, the filter button, the built-in agent and `AgentList.qml`;
`FilterMenu.qml` holds state, device, grouping, refresh and clear; `DetailPane.qml` holds the header and controls,
then `ActivityList.qml` and `AgentFacts.qml`. `Tone.qml` holds the words for states, actions and each kind of
activity; a new kind in `tinyagentos/trace_store.py` needs words there (`apps_tst_agents_look` fails until it has).

Stable object names for tests and agents: `searchField`, `sideFilter`, `filterMenu` (`stateAll`, `state_<state>`,
`deviceFilter`, `device_all`, `device_<device>`, `groupToggle`, `refreshButton`, `clearFilters`), `taosAgentRow`,
`agentList`, `deviceGroup`, `backButton`, `detailState`, `messageButton`, `action_<action>`, `confirmBar`,
`confirmYes`, `confirmNo`, `failureBar`, `activityHeading`, `activityLine`, `facts`. A row carries `agentName`,
`agentState`, `deviceName`, `deviceKind`, `deviceReach` and `status`. Start-up: `--agent <name>` opens that agent,
`--filters` opens the filter menu.

## Cluster: devices

The native Cluster app (`apps/cluster`, `taos-cluster`) is the devices page. A signed-in desktop reads `GET /api/devices` and, for the device that is open, `GET /api/devices/{id}/rights`. Each switch is one right the controller listed, with the same words as the web DeviceRights screen. A right that screen does not name is not shown.

The switch shows the controller's answer. While a save is in flight it stays on the previous one and says it is saving. A failed save puts that answer back and says why. A reply for a device that is no longer open is dropped. After a save, and when the window becomes active, the list is read again.

A narrow window (the shared compact width) shows the list or one device, with a way back. There is no sign-in form of this app's own: a signed-out session uses the shared sign-in card. An empty list, a controller that cannot be reached, and a controller without the rights route each have their own state. Removing a device, blocking one and pairing are not in this app.

The Machines page, reached with the same segmented control, lists each cluster machine, on or away, with its role, and shows its hardware: processor, memory, storage and graphics cards, but only where the controller actually sent a figure.

Covered by `apps_tst_cluster_logic`, `apps_tst_cluster_ui` and `apps_tst_cluster_touch`.

## Memory

The native Memory app (`apps/memory`, `taos-memory`) shows whether memory works, the sorted sessions, how
sorting works, each agent's memory settings and the service's settings. `apps/PARITY-memory.md` lists what
it matches and what differs.

Deep links: `--page overview|sessions|how|agents|settings`, `--item <session number or agent name>`,
`--date YYYY-MM-DD`, `--query <words>`, `--sheet model|service|rebuild`. Sorting, rebuilding and every
setting are offered to administrators only; rebuilding asks first. A failed read is said in the app's own
words; the controller's error text, which can carry paths, is not shown.
`apps/memory/tests/shots.sh <build dir> <out dir> [full|short] [theme ...]` draws the pictures against the
fake controller.

The client half is `taos-client/src/memory.rs` (the `memory.*` operations of the C ABI and `Taos::Memory` in
Qt), tested against `testing/fake_memory.py`. A store the controller does not have is sent as `{}` and is
`null` to the faces, never zero. No operation deletes a record.

## Routines

The native Routines app (`apps/routines`, `taos-routines`) is where the controller's scheduled routines are looked after. Its engine (`RoutinesEngine`) holds what each row and page says and every change; `src/cron.cpp` reads cron as the controller does (UTC) and words it in the computer's time; the QML only shows and calls. `apps/PARITY-routines.md` lists what it matches, what the controller does not do, and the client operation behind each change.

Every `/api/tasks` route is admin only. Tests: `ctest -R routines`, against `apps/routines/tests/fake_routines_controller.py`; pictures: `apps/routines/tests/shots.sh <build> <out>`.

## Models and providers

The native Models app (`apps/models`, `taos-models`) holds the models on your computers, the online AI services and the offline model; `taos-providers` still works and opens it on Cloud services. The provider engine (`ProvidersEngine`) holds what each row and page says and every change; the QML only shows and calls. `apps/PARITY-models.md` and `apps/PARITY-providers.md` list what it matches and the client operations behind each change, so an agent can do the same.

A key is an argument of one call and is never a property or part of any text. Replacing a key that other providers use gives this provider its own unless the person asks to change it for all of them. A list request asks every provider and can take over ten seconds, so there is only one in flight, the last list stays on the screen, and what the controller has just taken is shown at once; the order of a provider is the exception, it is shown as the controller then reports it. A message about one provider is shown under that provider only. Tests: `ctest -R 'apps_tst_(models|providers)'`, against `apps/models/tests/fake_providers_controller.py`.

## Calculator

The native Calculator (`apps/calculator`, `taos-calculator`) asks the controller for nothing and works signed out.
The arithmetic is C++ (`src/calcmath.cpp`), with no script engine; the web Calculator follows the same rules and
both run the same table, `tests/cases.json`. History lasts as long as the window and is beside the keypad when the
window is wide. Start arguments, also honoured by a running window: `--paste <text>`, `--keys <0-9 . + - * / = % C B N>`,
`--page history`. What matches the web and what is added: `apps/calculator/PARITY-calculator.md`. Tests:
`ctest -R apps_tst_calc`.

## Weather

The native Weather app (`apps/weather`, `taos-weather`) shows the current conditions for the place configured for
this computer, reading the same cache file as the login screen, so the place and units are one setting for both.
It works signed out. States: loading, no place chosen, offline (the last forecast with when it was fetched),
refused, error with a way to try again, and a very long place name. `apps/PARITY-weather.md` lists what it
matches and what is missing (search, 7-day forecast, recent locations, unit toggles). Tests: `ctest -R weather`.

## Calendar

The native Calendar app (`apps/calendar`, `taos-calendar`) shows day, week, month and a phone layout over the controller's calendars and events. `CalendarEngine` (C++) does the loading, the layout of overlapping events, time zones (local time on screen, the event keeps its own zone, days with a clock change have 23 or 25 hours), every change and the undo; the QML only shows and calls. Writes carry the event's `version`; a 409 reads the event again and keeps what was typed. `calendar.event_*` frames on the OS stream reload the range. Calendar operations of the client: `calendar.*` (see `taos-client-ffi/README.md`). Parity and what is missing: `apps/PARITY-calendar.md`. Tests: `ctest -R apps_tst_calendar`, against `testing/fake_calendar.py`; pictures: `apps/calendar/tests/shots.sh`.

## Controller behaviours the typed API accounts for

* `GET /api/notifications` returns every pinned grant row plus at most 20
  others, newest first (the store's default limit; the route passes none).
* Agent files are deleted into a host-side workspace trash
  (`/api/agents/{a}/workspace/trash`), not the container recycle bin that
  `GET /api/recycle` lists. `Files::trash` reads the former, `Files::agent_recycle`
  the latter.
* Shared folders can only be listed and uploaded to. `Location::supports` says
  which operations exist, and unsupported ones return `Error::Unsupported`
  without sending anything.
* File bytes go from disk to the controller and back inside `taos-client-ffi`
  (`files.upload`, `files.download`, `http.download`), so its `tokio` also
  carries `fs` and `io-util`. A download lands in a temporary file beside its
  destination and is renamed into place; see `native/taos-client-ffi/README.md`.
* There is no route to cancel a model download. `DownloadWatch::cancel` stops
  polling; the download keeps running on the controller.
* `/api/activity/models*` accepts only a session cookie, which is what this
  client uses.

## Where the controller differs from the port specs and the surface doc

Found by reading the source in this tree (line numbers are this tree's, which
is newer than the docs'). The typed API follows the source.

| Topic | Docs say | Source says |
|---|---|---|
| `pin-login` console header | surface doc 4B: send `X-taOS-Console: 1` | not required; only `routes/auth.py:12951` (`pin_login`) peer check |
| Scope vocabulary | `{project_scopes}` | also `valid_scopes` (`routes/agent_auth_requests.py:566`) |
| Deny bodies | deny takes `{reason}` | access-request deny takes no body (`:1776`); scope deny reason is optional (`:202`, `:2369`) |
| Notification list | capped at 100 client-side | server returns all pinned rows plus 20 others (`tinyagentos/notifications.py:247`, `:273`; route `routes/notifications.py:57` passes no limit); rows add `pinned` and `user_id` |
| Decision `created_at` | epoch seconds or ISO | always epoch float (`tinyagentos/decisions/decision_store.py:34`); both are still accepted |
| Gate decision kinds | four kinds | five: adds `collab_delegation_gate` and `shell_command` (`routes/decisions.py:41`) |
| Shared-folder shapes | `FileEntry` and `{id,name,description,agents[],created_at}` | listing rows are `{name,size_mb,modified}` (`tinyagentos/shared_folders.py:118`); folders are `{id,name,description,owner_type,owner_name}` (`:90`, `:93`) |
| Agent file delete | restore from `/api/recycle` | delete goes to a host-side trash (`routes/agent_workspace.py:236`, `:254`; `/workspace/trash` routes `:259` to `:301`), not the container bin of `routes/recycle.py` |
| `/api/recycle` | returns `status?` | no `status`; only `GET /api/agents/{name}/recycle` has it (`routes/recycle.py:80`, `:92`) |
| Review-stamp cycle | awaiting_review, approved, changes_requested | `approved` cannot go to `changes_requested` (`tinyagentos/projects/doc_review_store.py:27`); routes take the project id, not the slug |
| Download start | `{download_id}` | `{status,download_id,app_id,variant_id}` (`routes/models.py:517`), and 503 on insufficient VRAM (`:429`) |
| Download list | bare list | `{downloads: [...]}` (`routes/models.py:525`) |
| Download cancel | requested | no route exists |
| Workers for members | full record | reduced record: name, status, tier, kind (`routes/cluster.py:344`) |
| Provider models | `{id,name}` | seeded entries are `{name,size_mb}` with no `id` (`routes/providers.py:416`); entries also carry `api_key` for admins, whose value this crate never keeps (only `has_inline_key`) |
| Loaded models | has `host` | no entry sets `host` (`routes/models.py:855`, `:878`, `:896`) |
| `/api/activity` | lists | `zram`, `network` and `gpu.load` become `{}` on error paths (`routes/activity.py:91`, `:101`, `:106`) |
| Scheduler | statuses complete/running/error/rejected | also `queued`, `cancelled` (`tinyagentos/scheduler/types.py:34`, `:39`); routes answer 503 before the scheduler exists (`routes/scheduler.py:16`) |
| Model-activity stream | frames without ids | frames carry `id: <seq>` and `Last-Event-ID` resumes (`routes/model_activity.py:68`, `:119`); events add `owner` (`tinyagentos/model_activity.py:109`) |
| AI-stack restart | ok/partial/failed | also `noop` (`routes/system.py:258`) |
| `/api/events/stream` | resumable | its `id:` is a per-connection counter, so resume is off for it (`routes/event_stream.py`) |

Deliberately outside the typed API: the many other routes in the surface doc,
the notification source-to-app routing table (app logic), the project and
agent-workspace trash routes beyond what delete needs (they are included
because delete lands there), and WebSocket chat.

## The relocatable runtime (relative RUNPATH, patchelf)

`native/install-desktop.sh` (and `install-apps.sh --runpath`) rewrite every installed ELF's RUNPATH to paths
relative to itself (`$ORIGIN/...`), so the bundle unpacked anywhere (the netinst first boot unpacks it into `/`)
resolves its libraries without a build directory or a person's home. The rewrite goes through
`native/set-runpath.cmake`. `file(RPATH_SET)` can only replace a RUNPATH entry with one of equal or shorter length;
when the relative runpath is LONGER than the entry the file was built with (the web-apps engine links only a static
core, so its built RUNPATH is short), the script falls back to `patchelf --set-rpath`, which writes any length. So
`patchelf` must be installed wherever the bundle or the install scripts run (the CI `native-bundle`, `apps` and
`kwin-component` jobs install it); without it the script fails loudly rather than leaving a file pointing into a build
directory.

The bundle also carries, or the installer requires, every library those files need: `libtaosqt` and the libraries
Debian 13 has no package for (today `libzim.so.8` and its ICU) are in `/opt/taos/apps/lib`, with licence texts in
`/opt/taos/apps/licenses`; the rest come from the packages `taos-desktop-session` depends on. CI fails the bundle
otherwise (see `ci/README.md`, "Libraries in the bundle"). Plugin package programs get the absolute RUNPATH
`/opt/taos/qt/lib`, because a package is copied again for each person who installs it.

## taOS Setup (the first-run wizard)

`native/apps/setup/` is the taOS Setup app: the first-run wizard a person (or an
agent on their behalf) runs once to decide what the machine is. It is a pure QML
app over the controller's `/api/setup/first-run/...` routes
(`tinyagentos/routes/first_run.py`); it keeps no state of its own. Five pages:
a branded welcome (the taOS mark and one line of what taOS is), role (a new
controller, or a join), connect (the peer URL; a join shows the pairing code and
waits, then an approved success state with a Continue), account (the owner), and
done. The two role cards carry drawn marks (`NewTaosMark`, `JoinMark`), one
button style is used everywhere (`Btn`, primary and secondary kinds), and the
step bar marks completed steps with a check and the current step. The window is
responsive: a step rail on desktop, a step row on phone width. The desktop entry
is `my.taos.setup.desktop`; the binary is `taos-setup`. First boot leaves the
controller disabled until setup decides (see `distro/iso/taos-firstboot.sh`), so
the wizard is the only way the controller starts on a fresh machine.

Join pairing (item 4, manual PIN): joining is a real round-trip, not just an
address. The wizard requires a machine name (the worker identity), POSTs
`/api/setup/first-run/join`, and shows the pairing code the machine generated;
the controller owner enters that code and the machine's address in taOS >
Cluster > Add worker (the manual pairing route, `POST /api/cluster/pairing/
manual`). The wizard polls `/api/setup/first-run/join/status`, which claims the
signing key once the owner approves, persists it to the worker state dir, and
registers the machine as a worker (`POST /api/cluster/workers`, HMAC). A
restart resumes the pending pairing: `/api/setup/first-run` reports it and the
wizard returns to the join page. `taos-setup --tui` walks the same steps.

**Passwords are held only until handed over.** The wizard's account step, Settings > Network and the bar's network
menu empty a password field as soon as it is sent, and also on Cancel, Escape, Back, leaving the page, hiding or
closing. After a failure the person types it again. A new password field follows the same rule and gets a test
(`tst_account`, `tst_networkpage`, `test_netmenu`).

### taOStask (`native/apps/taostask`, `taos-task`, `my.taos.task`)

Native live monitor and controller for graphics card work, queues, priorities,
placement, and queue settings. Driven by a pure QtCore reducer (`TaskLogic`)
and `TaskEngine` over `/api/gpu/devices`, `/api/gpu/jobs`, `/api/gpu/stream`
(SSE, active only while the window is visible, with automatic fallback to
`/api/gpu/queue` and `/api/gpu/queue/events` when the stream endpoint is absent),
`/api/gpu/placement`, and `/api/gpu/queue/config`. All lanes, engines, labels,
and defaults come strictly from the controller API. The shared
`PlacementEditor` lives in `Taos.Apps 1.0` (`native/apps/common/qml/Taos/Apps/PlacementEditor.qml`)
for reuse across apps, as is the shared smooth `TaosScrollBar` (themed handle,
eased fade that honours reduced motion) for any list or flickable. Run `taos-task --sample` (or `--sample=cpu|amd|mixed|swap`)
to replay bundled sample scenarios without a controller.

### Projects tabs

In `native/apps/projects`, with one folder per tab. A project has tabs: a row under the project's name on a desktop (what does not fit goes into **More**), a row of pills
that scrolls sideways on a phone. **Board** is always there and first, unless **Overview** is ready. A tab shows only
once its `TabInfo.ready` is true; today none is, so the app shows Board alone.

- Keys: `Ctrl+PageUp` / `Ctrl+PageDown` move between tabs, `Ctrl+1` to `Ctrl+9` pick one, Left and Right move along the row.
- Flags: `--tab <id>`, `--file <path>` (opens Files), `--members` (the Members dialog). With `--card` or `--view` the
  default is Board. An unknown or unready tab opens the default tab and logs one line. A second launch forwards the
  same flags to the running window. The tab last chosen is remembered per project (`tabs.ini` beside the board cache).
- **One folder per tab.** `projects/<tab>/` holds `TabInfo.qml`, `<Tab>Tab.qml`, `tab.cmake`, `README.md`, and later
  `src/` (the engine) and `tests/` (`tst_projects_<tab>.cpp`, `fake_<name>.py`). `tab.cmake` appends to `PROJECTS_QML`
  and `PROJECTS_TAB_SOURCES` and calls `taos_projects_tab_test(<tab> tests/...)`, which builds `tst_projects_<tab>`
  (`apps_tst_projects_<tab>`). A card that builds a tab edits nothing outside its folder.
- A page is loaded the first time it is shown and gets `context` (`ProjectContext`: `projectId`, `slug`, `name`,
  `description`, `status`, `createdAt`, `leadMemberId`, `elementId` and `elementSlug` (both empty until elements
  exist), `state`, `errorText`, `refresh()`), `board`, `narrow`, `mid`, `active` and `startupArgs`. A page may
  declare `signal tabRequested(string id)` to move to another tab.
- `active` is true only while the page is really on screen: signed in, its tab chosen and, on a phone, the bottom
  bar not on **Search** or **My work**. Do no work while it is false. A page can be created with it false. From
  Search, the bottom bar's **Board** returns to the tab that was left; pressed again it goes to the board.
- Sign-out, or a session that ends by itself, forgets the project: the board engine, `ProjectContext`, the Members
  panel and the disk cache are emptied and every tab page is destroyed. A page's engine therefore belongs to the
  page (created by it, gone with it); never keep a person's data in a singleton.
- A tab has to allow for two things. A session that ends by itself (a 401) destroys its page even when the desktop
  signs the same person in again a moment later, so a page with text being written saves its own draft as it is typed
  (kept per person, gone at sign-out) or accepts the loss. And `active` does not look at the window: it stays true
  while the window is minimised or behind another one, so a page that polls or plays something also checks
  `Window.visibility` and, if it matters, `Window.active`.
- The board engine counts every change to a card (`m_cardRev`). A read, of one card or of the whole board, that was
  asked before the latest change does not replace the card: it keeps what is on screen and is read again. Anything new
  that writes to the engine's cards bumps the count.
- `create/` holds the new project form (`create/README.md`). It is included like a tab folder but is not a tab. "New
  project" (sidebar, a phone's project list, the screen with no project), `Ctrl+Shift+N` and `--new-project` open
  it; `POST /api/projects` (a person's session only) creates, and the new project opens on its board.
- The fake controller loads every `<tab>/tests/fake_*.py` (module names unique across tabs); see the top of
  `tests/fake_projects_controller.py`. `tests/shots.sh <build> <out> tab <id>` takes that tab's screenshots
  (desktop, 3840x1200, mid and phone, dark and light; `THEMES="parallax workbench"` repeats them per theme).

### Projects > Members (`native/apps/projects`, `MembersPanel.qml`)

The Members button (a people icon on a phone) opens the project's members and open agent invites. Rows show
each member's name, `@handle`, kind and registry status (`GET /api/projects/{id}/members` joined with
`GET /api/agents/registry`; a member the registry does not know shows "Status unknown"). "Invite an agent" mints
through `POST /api/projects/{id}/invites` with `{scopes, approval_mode, kind, ttl_secs}` (kind `agent` or
`cloud_agent`; the scopes are the web dialog's defaults: `project_tasks`, `canvas_read`, `canvas_write`,
`files_read`) and shows the link (`<active controller>/i/{invite_id}`), the PIN and a message for the agent, each
with Copy, once: Done, closing the panel or switching project drops the PIN. The name for the agent is not a mint
field; it goes into the message, for the agent to send as `label` when it redeems. Open invites are revoked with
`DELETE /api/projects/{id}/invites/{invite_id}`; removing a member asks first and calls
`DELETE /api/projects/{id}/members/{member_id}`. Only the owner and admins see members or may invite (the
controller's `require_owner_or_admin`). `taos-projects --project <id> --members` opens the panel, `--invite` opens
it on the form. Logic is in `src/membersengine.*`; the shared `CopyField` is in `Taos.Apps`.

### Settings: how the window is built (`native/apps/settings`)

Settings is its own CMake project. It adds `native/apps/common` as a subdirectory and links the shared parts of the
look into the binary (objects and embedded resources), so installing it needs no new library or QML file.

One page frame (`PageFrame`: the title, a centred column, loading, error with Try again, deep links), one group
(`SettingGroup`) and one row (`SettingRow`: a label, one short line, the control at the right, anything wide below)
make every page. A row or group carries the `settingId` of the catalogue, which is how search and `--setting` find
it. `Choice` is the shared `Segmented` showing what is stored. The side column is the shared `SideList` with
`SectionList` in it; each section's group header comes from the catalogue (`groupTitle`).

Appearance draws Dark, Light and Follow the day as small desktops from each variant's own colours and the current
wallpaper (`SettingsContext::modePreview`, read only). Tests: `tests/tst_newlook.cpp` (`ctest -R settings_newlook`).
Appearance > Lock screen (`qml/LockPictureGroup.qml`) chooses the desktop picture or one of its own for the lock
screen; engine `shell/common/thememanager_lock.cpp`, test `tests/tst_lockpicture.cpp` (`ctest -R settings_lockpicture`).
Pictures of every page and state: `look_shots <outdir> [loading|offline]`.
The picture programs draw with the software renderer; `TAOS_SHOTS_RHI=1` on a test X server of your own draws them with the
graphics renderer, which clips and rounds as the desktop does. `TaosSwitch` never keeps a tap: it shows what
`checked` is bound to, so the owner stores the choice and the switch follows.
Its side column is `Look.sideShort`, its page column `Look.pageWidth` and its group corners `Look.radiusGroup`.
The Wi-Fi and Bluetooth models give rows a `detail` role: `description` without the name, for a line under it.

### Settings > Graphics and memory (`native/apps/settings`, section `gpu`)

Per app, engine, model and app in an app group: which graphics cards it may use (Any card, the default, or the
cards chosen) and a memory limit under Advanced. Cards, names and live memory use come from `/api/gpu/devices` (and
the `/api/gpu/stream` `devices` frames while the page shows); stored choices from `/api/gpu/placement`. A change is
applied with `PUT`/`DELETE /api/gpu/placement/{kind}/{id}`. Apps in this computer's app groups are listed from
`taos-appgroups groups|list|placement get --json` and set per app with `taos-appgroups placement set <app-id>
[--gpu auto | --gpu <pci> ...] --memory default|none|<n>MiB --json` (reset: `placement clear <app-id> --json`); see
`native/shell/appgroups/README.md`. The controller names a card by uuid and the CLI takes a PCI address: they are
matched through the `cards` list `placement get --json` returns (uuid from this computer's NVIDIA driver). The
card list itself is the controller's, which is right only when the controller is this computer; a card this
computer cannot hand to an app shows "Not available to apps on this computer" and is never guessed. "Any card" for
such an app is the CLI's automatic card (the one with the most graphics memory), and its memory limit is its app
group's (a group holds the largest limit of its apps; with no setting the page shows the app's or the group's default,
8 GB in a new group, and only switching the limit off sends `none`). An app without the `gpu-compute` grant gets the memory limit
only. The page asks first, says what the change does, and never restarts anything (it passes on the CLI's
`restart_needed`). A memory limit is offered for models and apps in app groups only (the controller applies a
model's cap; an engine's or app's is not applied yet). Graphics memory budget and Combine memory are shown but not
switchable yet. Deep link: `taos-settings --subject <kind>:<id>` (kinds `app`, `engine`, `model`, `groupapp`
for one app in an app group, and `appgroup:<group>`, which opens the group's app when it has one and otherwise lists
its apps). Engine: `src/gpupage.*` and `src/gpupagegroups.cpp`; rules: `src/gpuplacement.*` and
`src/gpugroupapp.*`; tests: `tests/tst_gpuplacementpage.cpp` (`ctest -R gpuplacementpage`, with a fake
taos-appgroups that answers only the real CLI's forms); screenshots: `gpu_shots <outdir>`.

### Settings > Desktop and windows: keyboard shortcuts on a phone

On a phone (`Taos::phoneChrome`, never the window's width) with no keyboard one can type on, the Keyboard
shortcuts group is not shown, search does not find the entry (nor the Desktop section by "keyboard", "shortcuts"
or "keys"), and `--setting desktop.shortcuts` goes nowhere. With a keyboard attached, and always on a desktop,
everything is there. "A keyboard" is a device in `/proc/bus/input/devices` whose `KEY` bitmap has every letter
key: a phone's power and volume keys and headset jack are `kbd` devices too. It is read when the page is shown
and when a search runs, so a Bluetooth keyboard connected while Settings is open counts the next time.
Code: `src/inputdevices.*`; tests: `tests/tst_inputdevices.cpp` and `tests/tst_keyboardshortcuts.cpp`
(`TAOS_INPUT_DEVICES` names another file, for tests).

### Store: the section pills on a phone

In the narrow layout the sections are a row of pills that a finger can swipe. On a phone the selected pill is
scrolled into view when a section is chosen; once a finger has moved the row it stays where it was put, through a
catalogue refresh or a width change, until another section is chosen. When the row does not fit, the gap between pills is opened so that the pill cut by the
right edge shows about half of itself (computed from the pills' own widths, so no font is assumed). Narrow
desktop windows keep the 6 px gap and do not scroll by themselves. Code: `apps/store/qml/Main.qml`
(`sectionPills`); tests: `apps/store/tests/tst_store_pills.cpp`.

On a phone the group picker (`GroupPicker.qml`, the install card and Move to group) also leaves room between a
field or group row and the small button under it, computed from their heights, so their 44 px reaches do not
overlap. `group_picker_reaches` (`tst_store_touch.cpp`) holds the gaps and runs the touch walk's measure on the card.

## Apps of other computers (`native/shell/remoteapp`, `taos-remote-app`)

An app that runs on another computer of the cluster, in a window of its own on this device: `taos-remote-app
<machine> <app>` plays the picture of the streaming engine there and sends touch, pointer and keys back. No pairing
page and no PIN: both sides know the other's certificate beforehand. Files, gestures and the build are in
[`shell/remoteapp/README.md`](shell/remoteapp/README.md). It has a CMake project of its own, because it needs
moonlight-common-c and FFmpeg, and a CI job of its own (`.github/workflows/native-remoteapp.yml`) that builds it for
the phone.

## Shared app kit (`native/apps/common`, QML module `Taos.Apps`)

Every first-party app draws from the same parts, so a fix here reaches all of them.

* **Activity** is its own CMake project (`native/apps/activity`) and adds `native/apps/common` as a
  subdirectory itself, before `src` and `tests`, then calls `taos_apps_use_common` for the app and
  each program that loads its pages. Its layout and states are in `apps/PARITY-activity.md`.
  `MachineSections` shows the other machines from `GET /api/activity/devices`: `Devices::convert()` turns one of them
  into what `Meters` draws, a figure that is null stays unknown and is never a 0, and there are no charts because
  nothing past is kept. The Repeater counts, it does not take the list, so new figures leave opened lines and the
  keyboard focus alone.
* **Meter and chart tokens** in `Look`: `chart1` and `chart2` are the first and second line of a chart (accent
  and purple, so two lines tell apart in every theme; a legend with words is still needed). `sideNarrow`,
  `meterRow`, `meterName`, `meterValue`, `chartHeight`, `coreHeight`, `discHead` and `discRow` are the sizes of a
  meter line and its discs.

* **Icons** are `Glyph { name: "..." }`. The names are the keys of `paths` in
  `Glyph.qml`. A name that is not there draws nothing and logs a warning, and
  `apps_tst_glyphs` fails for any name an app's QML or C++ asks for that does not
  exist. Add the path (24 unit grid, stroke only) in the same change that first
  uses it. A glyph stays in the middle of its item when a control stretches it.
* **Touch targets.** On the phone every control answers to a tap anywhere in at
  least `TaosStyle.minHit` (44 px) around its middle. The rules and `TouchTarget`
  are in `Taos.Style` (`qt/style/Taos/Style`), so apps with and without the kit
  share them; `Look` passes the names on. Two rules decide what applies where.
  The invisible reach follows the width alone (`isCompact`: a window narrower
  than `TaosStyle.compactWidth`, 720 px). A new small control gets it with one
  line inside it, `TouchTarget {}`, and looks the same. Reach cannot be borrowed
  from a neighbour: stacked rows, wrapping pills, short choices side by side and
  close pairs need room, so there the item itself grows to 44 px and keeps its drawn part (insets, as
  `SidebarItem` and `Pill` do) or the layout's spacing widens. Take that spacing
  from the item's `implicitHeight`, not from a number, where the font decides the
  height (a plain `TextField`). Anything you can
  see like that (a taller or wider item, more spacing or margin) follows the
  phone: `phoneRoom(width)`, which is a compact window in a process started with
  `TAOS_PHONE_CHROME` exactly `1` (`Taos::phoneChrome`, the one place that reads
  it; unset means not a phone). So a narrow desktop window looks as it did and
  gets the invisible reach only: its pills, tabs and close rows can still be
  under 44 px. `SidebarItem` is the exception: it grows in every compact window,
  as before. A wide window is unchanged.
  A control that grants rights ("Make project lead") keeps its reach clear of its
  neighbours' altogether: its margin comes from the real heights of both. In a compact
  window without that room it has no reach above its own box (`TouchTarget.upward`).
  The consent card's Allow and Deny take the same room from whatever stands right above them,
  scope tick boxes included. In Settings a drop down's list stays inside the window, and on a
  phone it is as tall as its rows, up to what the window has room for.
  On a phone (`phoneRoom(width)`) a scroll bar takes no finger: the list still flicks, and a tap at a row's end
  is the row's. While it shows, the Basic style draws such a bar with a 2 px handle instead of 6 px (a bar with
  its own `contentItem` keeps its width). A narrow desktop window keeps its bar, 6 px and draggable with the
  mouse, so a finger on such a window can still lose the end of a row to the bar. Bind it where the bar or the
  `ScrollView` is declared, as `interactive: <phoneRoom> ? false : undefined` (`undefined` keeps the style's own
  behaviour; a plain `true` would stop a `ScrollView` standing its bars down for a touch elsewhere).
  A full screen `Inspector` takes every press, so nothing under it can be tapped. Test a control with a real press just
  outside the visible edge (`apps_tst_kit`).
  The touch tests (`*_touch`, sharing `apps/tests/touchwalk.h`) walk every app's pages in a
  540x1200 window at scale 2, as the phone runs them, and fail on any pressable that loses part of its
  target. The target is the drawn box, widened to 44 px where it is smaller, and all of it is tried
  (points at most 4 px apart, so a loss of 4 x 4 px, or one 4 px long at an edge, cannot slip through).
  A part is lost when the control does not reach it, when a clip or the window edge leaves less than 44 px
  and no scrolling brings it in, or when a press there goes to another pressable. A smaller pressable
  inside the control's own box is not another one, as far as its own 44 px go and only while those do
  not take nine tenths of the control; a control wholly under a sheet or scrim is not part of the page. A disabled neighbour takes nothing; the walk names what it would take. A disabled control takes no press and is not measured;
  like one off screen or behind a layer it is printed by name. A state with a list, a row or a button
  that only shows after an action (typing, joining a network, opening a list) needs its own page in
  the test. `TOUCH_SHOTS=<folder>` saves a picture of each page.
  Delegates a `ListView` has put away for reuse are left out: Qt culls them, so no press reaches one
  (`tst_touch_kit` holds that with a real touch). The same test holds with a real touch that a scroll bar takes the
  end of a row also while it is not drawn, on a list that fits as well.
* **Empty and error states** are `EmptyState`; it centres in whatever width its
  layout gives it.
* **Reading width.** A column of reading, forms, tabs or a feed grows to
  `Look.readWidth` (720 px) at most and stays in the middle of a wide window
  (Decisions and Notifications do).
* **Disabled buttons** are a flat neutral fill (`Look.disabledFill`) with their
  own text colour (`Look.disabledText`), never a faded accent.
* **Focus the app moves by itself** (to the next question after an answer) never
  lands on a button that grants or sends something: a second Return would press
  it unread. The question card in Decisions puts it on "Add a note" instead.
* **Figures.** `tnum` (figures of one width) is for numbers only: on words it
  spreads hyphens apart. The text items take `tabular: true` for a number.

### The parts of the new look

No app draws its own of these. An app switches to them when it is redesigned;
Agents has. All colours come from `Look`, and every control has a keyboard
focus ring.

| Part | What it is |
|---|---|
| `Avatar { filled: true; size: 44; key: id }` | Full colour with a white glyph or a `picture`. `agentColor` wins, else a steady colour from `key`. Without `filled` it is the quiet tile it always was. |
| `PersonRow` | `name`, `status`, `time`, `newCount` or `dot`, `labels: [{text, tone}]`, `selected`, `attention`, `problem` (status in the danger colour and bold; offline wins), `offline`. 38 px avatar, 44 on a phone. |
| `GroupHeader` | `title`, `count`, `groupColor`, `open` (bind the list's `visible` to it). A heading for a screen reader. |
| `PillButton { big: true }` | 36 px, 44 on a phone. Without `big` it is as before. `danger` writes a quiet pill's words and glyph in the danger colour. |
| `RoundButton` | Icon only, 36 or 44 px. `accessibleName` is required and it warns without one. |
| `SearchField` | 38 or 44 px, round, with a clear button and Escape; `escaped` says Escape was pressed. |
| `AskCard` | `question`, `detail`, signals `reply`, `approve`, `reject`, `openRequest`. When the words need more than 4 lines there is no tick, only `Open`. |
| `SideList` | The side column: `title`, a round action, search (`query`), an optional round filter (`filterActive` paints it solid; `filterItem` anchors its menu), then its children. `searchItem` is the box, `searchObjectName` renames it. 336 px, the whole window when narrow. |
| `ListDetail` | A list beside one open item: `list`, `detail`, `detailOpen`, `detailTitle`, signal `backRequested` (the owner closes). It decides by its own width with `Look.isCompact`; narrow shows one pane with a back control, and the open item keeps its state. |
| `ConfirmSheet` | A shared dialog that asks for confirmation with `title`, `detail`, `confirmText`, `destructive`, `busy` and `errorText`. Emits `accepted` and `rejected`. Regular and wider: a centred dialog up to 420 px. Compact: a sheet from the bottom, full width. Focus starts on Cancel when destructive. Tab stays inside, Escape and a press outside reject, and focus returns to the control that opened it. `accepted` does not close it: the owner sets `busy` while it works, then calls `close()` or sets `errorText`. |
| `ColorLabel` | A dot and a word in one of `Look.hue()`'s colours. |
| `FormSheet` | The form box of an app (title, fields, buttons as children): a centred card when wide, a sheet from below under 720 px. `boxWidth`, `busy` (no dismissal while saving), `dismiss()`, `boxName` (the box's objectName). Used by Models and Calendar. |
| `TaosSwitch` | An on and off switch, 46 by 28. `label` is its spoken name, `flipped(on)` fires only when the person changes it. |
| `Segmented { pill: true }` | Fully round, the choice on the window ground. `fill` shares the width and wraps long words; `held` leaves the choice to its binding, so a refused save never shows. A segment may carry its own `objectName`. |
| `TaosField { pill: true }`, `TaosCombo { pill: true }` | Fully round on the quiet control fill. |

```qml
SideList { title: qsTr("Agents"); actionGlyph: "plus"; actionName: qsTr("New agent")
    PersonRow { Layout.fillWidth: true; name: agent.name; status: agent.status; personKey: agent.id }
}
```

`apps_tst_look_parts` holds the parts to this, and
`python -m pytest native/ci/test_look_parts.py -q` (with `CMAKE_PREFIX_PATH` set
to a Qt install) builds and runs it with the other kit tests.
`taos-look-gallery` (built with the tests, never installed) shows every part in
every state: `--view=states|scene|detail|empty|offline|long`.

### Settings > Notifications (`native/apps/settings`, section `notifications`)

The pop-ups of `taos-toasts` (see `native/shell/README.md`, "Toasts"): Do Not Disturb, the corner they appear in,
how long they stay, how many show at once, which screens, and a pop-up switch per app for every app that has
notified (mute keeps the notification in the Notifications history; it only never pops up). It reads and writes
`~/.config/taos/notifications.json` through the shell's own `ToastSettings` (compiled in from
`native/shell/toasts/src`), so Settings and `taos-toasts set|mute|dnd` share one set of rules, and a running
`taos-toasts` follows every change at once. When `taos-toasts` is not installed the page says so and still saves.
Tests: `tst_settings` (`notifications*`); screenshots: `settings-shots <outdir>`.

## Sign-in on a paired worker node (pair once, signed in everywhere)

`taos-session sso` asks the local sign-in socket (`/run/taos-sso/desktop-sso.sock`) for this Linux account's
session. On a desktop or phone with no local controller the socket is served by the worker's node sign-in
service (`tinyagentos/worker/node_signin.py`), and its answer names the hub the session belongs to
(`base_url`); that URL is stored in the session file, so every app restoring it talks to the hub, not to
`TAOS_URL`. While the hub owner has not yet approved this account (`pending_approval`) no session is stored,
`taos/sso-pending` is written, the sign-in form says the computer is waiting for approval, and the service
keeps asking every 30 s so the person is signed in by itself once the owner approves. A final refusal
(`approval_denied`, `approver_mismatch`, or `not_opted_in` when the person turned sign-in from this machine
off) and an unpaired node (`unpaired`) are like no socket: nothing is stored, nothing says "waiting", the
service exits and the sign-in form is the way in. A phone runs `taos-session sso --wait` (mobile profile): there no
socket and an unpaired node do not end the service, it asks again after 2, 5, 10, 30 and then every 60 s
(`TAOS_SSO_RETRY_MS` sets the longest pause) and at once when the socket appears. Code: `qt/taosqt/desktopsso.*`, `qt/taosqt/desktopsession.*`; tests:
`qt/tests/tst_sessioncli.cpp` with `testing/fake_sso.py` (modes `node`, `pending`, `unpaired`, `denied`).

## Installing an update on a running desktop (order, and what to do if the screen goes black)

Run on the machine, as root, from a copy of the tree and the build directories on a real disk (not a RAM `/tmp`):

1. `native/install-update.sh ... --check-only`. It stages everything, loads the final layout with an EMPTY environment (every binary, library and plugin must resolve inside the layout; the greeter must start from it), validates the complete sway config with the real compositor, and installs nothing. Fix whatever it reports first.
2. `native/install-update.sh ...` (the same options, without `--check-only`). The rollback script is written before anything changes and its path is the last line printed. Nothing is restarted.
3. As the logged-in person: `native/restart-desktop-pieces.sh --reload` (from a terminal inside the desktop, or over ssh with `SWAYSOCK` set). It stops the pieces and starts them through the compositor (`swaymsg exec`), so they get the session's `WAYLAND_DISPLAY` and D-Bus address and not the ssh shell's. No window is closed.
4. Only after step 3: `native/retire-interim-signin.sh --user NAME`. While the interim unit holds the sign-in the installed one is not started beside it (the session says so). The script records the unit's command, stops it, starts the installed service, and waits up to 30 s for `taos-session status` to report a session; if it does not, it stops the new service and starts the interim unit again from the recorded command. The interim copy is removed only after that check passes.

If the screen goes black or a piece does not come back after an update:

* From another machine over ssh, or from a text console (Ctrl+Alt+F3): `sh /opt/taos/desktop-rollback-<stamp>.sh`, then, as the logged-in person, `native/restart-desktop-pieces.sh --reload`. The backups are in `/opt/taos/backups/<stamp>/` (a tree of their own, never beside the thing they back up; a backup that was interrupted stays `<name>.part` and is ignored). The rollback copies each complete backup beside its target and swaps it in; the replaced files stay as `<name>.rolledback-<time>`. It is safe to run twice.
* Ctrl+Alt+Super+G wakes a blanked monitor (`~/.config/taos/sway.d/90-display-wake.conf`); it is not touched by the installer.
* The greeter loads the runtime in `/opt/taos/qt` before anyone logs in: if that directory is broken the login screen is black. Restore it with the rollback script (it restores `/opt/taos/qt` too).
* The installer never edits files under a person's home.

## Software update

`native/update` (`taos-desktop-update`, package `taos-update`) updates an installed desktop: signed versions only,
beside the running one, with a way back. Once a desktop is in that layout, `install-desktop.sh` refuses to
install over it. See `native/update/README.md`.

The session supervisor also runs `taos-polkit-agent`, which starts the installed polkit password window at
sign-in (KWin reads no autostart files). `TAOS_SHELL_NO_AGENT=1` turns it off.

Settings > Software update (`native/apps/settings`) is its face: it runs `taos-desktop-update status` and `check`
as the person and `install`/`back` through pkexec. Agents use the same command.
