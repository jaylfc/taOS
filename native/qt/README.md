# taosqt: the foundation for native taOS apps (Qt 6, QML + C++)

Every native app talks to the controller through this layer. Layers:

```text
QML / C++ app
  taosqt (C++, QObject)      native/qt/taosqt        Session, Client, Reply, EventStream, LiveQuery, JsonListModel
    taos_client.h (C ABI)    native/taos-client-ffi  one callback, integer ids, JSON in and out
      taos-client (Rust)     native/taos-client      REST, SSE, cookie session, CSRF, error mapping
```

Interfaces are QML and C++. Rust is used only for the UI-less client. No cxx-qt.

Build and test (Qt 6.8 is the floor; deprecated Qt API is an error from 6.8):

```text
native/qt/check.sh                 # cmake + ninja -j2 + ctest, offscreen
cmake -S native/qt -B build -DTAOS_CARGO_OFFLINE=ON   # use the cached crates
```

Every test here carries the label `foundation`; a build that pulls this folder in without building it
runs `ctest -LE '^foundation$'`.

The tests run against `native/testing/fake_controller.py`, a stdlib Python
server that enforces the session cookie (or bearer token), the CSRF header on
mutations and the constant `User-Agent`, and can delay, fail, expire sessions,
drop the event stream and burst events on command.

## Using it

```cpp
Taos::Session session;                                   // controller at 127.0.0.1:6969
connect(&session, &Taos::Session::signInRequired, this, &MyApp::showSignIn);
session.start();                                         // later: session.signIn(user, password)

// one request
Taos::Notifications(session.client()).list()->then(this, [](const Taos::Result &r) {
    if (!r.ok()) { status(r.error.userMessage()); return; }
    use(r.value.toArray());
});

// a list that stays current (the usual app pattern)
auto *q = new Taos::LiveQuery(session.client(), u"notifications.list"_s, {},
                              {u"notification.added"_s}, {u"id"_s, u"title"_s, u"read"_s}, this);
q->start();        // QML: ListView { model: q.model }; q.live, q.loading, q.errorText
```

Rules the layer keeps for you:

* A 401 anywhere (request or stream) is ONE `Session::signInRequired` (and one
  `Client::unauthenticated`), however many calls fail together. Streams that
  stopped for lack of a session restart by themselves after sign-in.
* The controller being unreachable is `Client::Reconnecting` plus
  `Error::Network`; streams retry with backoff by themselves.
* `Error::userMessage()` is the sentence to show (the controller's own words
  when it sent them). Never build text from the kind.
* Deleting a `Reply`, `EventStream`, `LiveQuery` or the `Client` cancels the
  work in the transport (the server sees the connection close) and nothing is
  delivered afterwards.
* All signals arrive on the thread that owns the `Client`.

## Writing an app

A first-party app is QML only. `taos_add_native_app(APP_ID my.taos.dashboard
DISPLAY_NAME Activity QML_MAIN Main.qml QML_FILES ...)` generates `main()`
(`Taos::runQmlApp`): single instance, a `Session` on `TAOS_URL` (default
`http://127.0.0.1:6969`) whose credentials are the shared desktop session, the
default client, the `Taos` QML module and `Taos.Style`. In QML: `Taos.session`,
`Taos.client`, `Taos.call(op, args, function (ok, value, error) {})`, and
`LiveQuery { op: ...; running: Taos.session.state === Session.SignedIn }`.
All `LiveQuery` objects of an app share ONE `/api/os/events` connection and
refetch on every (re)connection of it, so no event is lost in a gap.
A second launch hands its arguments to the running app (`Taos.activated(args)`) and
exits; the running app shows its window and asks the window engine (`taos-window
focus`, by process id) to bring it forward, because KWin does not let a window raise
itself without an activation token. Decisions takes `--tab=pending|archive|withdrawn`,
`--item=<decision id>` and `--kind=<metadata kind>` (for example `device_pairing`),
on a first launch and on a second one.
In the taOS desktop session (`XDG_SESSION_DESKTOP=taos-kwin`, a Wayland window) a `TaosWindow` has the desktop's
own window frame, like every other program, in the look the person chose; it draws no title bar and no resize strips.
Its menus and shortcuts stay; when the top bar does not show the menus, a row with their button opens above the
app's page. Everywhere else the app draws its title bar itself, so no window is ever without buttons. The decision
(`Taos::desktopDrawsFrame`) must stand before the window is made, so it is not a switch to flip after loading.
Test in the real KWin: `native/kwin/tests/window-fit/check_app_frame_kwin.py`.

On a phone (`TAOS_PHONE_CHROME=1`, exactly `1`, set in `/etc/taos/shell.env`),
`runQmlApp` (and Settings' own `main()`) calls `Taos::applyPhoneChrome` after loading: a
`TaosWindow` loses its taOS title bar and stays frameless, so neither it nor the compositor
draws window chrome; the phone shell shows apps full screen with its own switcher.

**Resizing.** A `TaosWindow` with its own title bar is frameless, so the compositor gives it no edges; `ResizeHandles`
(in `TaosWindow`, nothing to add in an app) calls `Window.startSystemResize` from strips inside the window: 6 px along
the sides and the bottom but 3 px along the top, so the title bar moves the window from every other row, and at each
corner two 16 px bars along the edges. Where a scroll bar lies under an edge strip only the outermost 2 px
resize, so keep a scroll bar's handle 2 px in from the edge (the Basic style does) and put nothing to click within 6 px
of an edge. No strips when maximised, full screen or on a phone, nor in a direction with `minimumWidth ==
maximumWidth` (or height). Qt does not say when a window is tiled, so a tiled window keeps its strips. The minimum size
is respected. Test: `ctest -R resize-kwin` drags and clicks with a real pointer in a private virtual KWin (needs
`kwin_wayland` with the Breeze decoration; skipped without it, `TAOS_TEST_REQUIRE_KWIN=1` fails instead).

## Credentials

Default for desktop apps: `DesktopSessionTokenSource`. One sign-in per desktop
login: the session snapshot is `$XDG_RUNTIME_DIR/taos/session` (dir 0700, file
0600, owner-only, atomic write, ignored if not owned by the user or readable by
others). The first app to sign in writes it; the others pick it up (also while
they are waiting at a sign-in prompt); sign-out deletes it; a session the
controller refuses is dropped.

Switching controller: `Session::switchController(url, user, password)` signs in
on the new controller first; on success it re-points the `Client`
(`Client::setBaseUrl`, which cancels replies still in flight) and rewrites the
session snapshot with the new base URL, so every app's watcher follows without
a second sign-in. On failure nothing changes and `signInFailed` is emitted. The
password is only sent to that sign-in and never stored. Settings > Controller is
the UI for it, and About shows the current controller.

## Replacing the credential source

`Session` asks a `TokenSource` for credentials (`session.h`). Shipped: the desktop session
store (default), password (the sign-in form), the host-local bearer token
(needs the controller to accept Bearer on `/auth/me`), a saved session from the
keyring. For the per-person session of the accounts design
(`files-and-accounts.md` section 4; apps hold a scoped token, never the user's
session, `app-model.md` section 3) write a `TokenSource` whose `acquire()`
asks the account service and calls `Session::useBearerToken()`. No app changes.

## App conventions

* App id: `my.taos.<web registry id>` (lower case, hyphens as in
  `desktop/src/registry/app-registry.ts`: Activity is `my.taos.dashboard`,
  Routines is `my.taos.tasks`, Decisions `my.taos.decisions`), so the agent's
  open-app commands map to both the web and the native app. app-model.md has
  no id scheme of its own. The same string is the Wayland
  `app_id` (`QGuiApplication::setDesktopFileName`, done by `Taos::App::configure`),
  the `.desktop` file base name, `StartupWMClass`, the icon name and the
  single-instance key, so the window switcher can show the name and icon.
* `app/app.desktop.in` is the template; `cmake/TaosNativeApp.cmake`
  (`taos_add_native_app`) builds the executable and writes and installs
  `<id>.desktop`.
* One instance per app and user: `Taos::SingleInstance` (QLocalServer; the
  second launch forwards its arguments and exits).
* QML style: `style/Taos/Style` (`TaosStyle` tokens named like the
  `graphite` theme (the person's theme from appearance.json, live), and `TaosWindow` with a connection banner). It becomes a
  binding to `native/shell/common`'s `Theme` once that library is merged.

## Channels

`Taos::Channels` (`taosqt/api.h`) wraps the `channels.*` ops of the C ABI. A token is only ever sent.

## Providers and keys

`Taos::Providers` and `Taos::Secrets` (`taosqt/api.h`) wrap the `providers.*` and `secrets.*` ops of
[taos-client-ffi](../taos-client-ffi/README.md). Keys are write only; an app clears its field and its string as soon as
`Secrets::create` or `replace` has returned the Reply.

## Routines

`Taos::Routines` (`taosqt/api.h`) wraps the `routines.*` ops of
[taos-client-ffi](../taos-client-ffi/README.md). Every route is admin only.

## Not covered here

Typed C++ structs for the rows (apps get JSON; `JsonListModel` exposes the
keys as roles), WebSocket chat, the file domain ops (`taos-client` has them;
add ops to `taos-client-ffi/src/ops.rs` and the header).

## Memory

`Taos::Memory` (`taosqt/api.h`) wraps the `memory.*` ops of the C ABI: stats, the session catalog, sorting and
rebuild, the service's settings, the memory model, the service address and each agent's memory settings.

## Which machine a row is about

Apps never compare `"local"`, `"controller"` or host names themselves. Rows carry
`device_id`, `device_name` and `is_controller`; `Taos::Machines::of(client)` turns
a row into words (`label(row)`, `isHere(row)`, `controller()`), from the
controller's answer to `GET /api/cluster/this-computer`. The rules themselves are
in `taosqt/machinewords.h`, header only, for shell parts that do not link
`taosqt`. "this computer" is said only where the ids match; not known means names
only.
