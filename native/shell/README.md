# taOS native shell

Components of the native taOS desktop shell, built from one tree with CMake
(Qt 6 / QML). The Rust workspace in `native/` (`taos-client`) is separate and
untouched by this directory.

| Component | State |
|---|---|
| `bar/` : `taos-bar`, the status bar | version 0 (this README); on the phone with a panel to pull down (`PhoneBar.qml`, `PhoneShade.qml`, `phoneshade.h`) |
| `greeter/` : `taos-greeter`, the login screen (a greetd greeter) | version 0 (section below) |
| `overview/` : `taos-overview`, the Alt+Tab window switcher and the workspace overview | version 0 (section below) |
| `weather/` : `taos-weather-cache` and its systemd units | opt-in weather for the login screen |
| `notifyd/` : `taos-notifyd`, the freedesktop notification server | version 0 (section below) |
| `pilld/` : `taos-pilld`, the headless pill state daemon (`my.taos.Pilld`) | version 0 ([its README](pilld/README.md)); started by the KWin profile and fed by `taos-notifyd` and `taos-bar` |
| `piecehost/` : `taos-piece-host`, stands in for a piece that is a script, so that every installed updater sees it running | used by the wallpaper ([its README](piecehost/README.md)) |
| `dock/` : `taos-dock`, the floating glass island dock | version 0; apps island first on the left, measuring islands (`MetricFace.qml` / `DockMetrics`, sharing `common/stats/localstats.cpp` with the overview desktop at 2 s and controller `GET /api/agents/working` at 15 s with single in-flight guard and `common/lockwatch` fail-closed lock gating, section 6 fold order, AI limits rings from `GET /api/ai-limits` with a panel and a warning, see "Dock AI limits island"), status island with live quick settings, live pill island (`PillFace.qml` / `PillClient` over `my.taos.Pilld`; music and a timer as in the approved picture: cover, title over artist and bars at rest, and on a press the open card with cover, position bar, the controls the player offers and the timer row `5 min`, `15 min`, `Focus 25`; the card takes keyboard input, position bar included (opened with the mouse, only Escape), and closes on a click elsewhere without eating it; a question of an agent stays in the pill until it is answered, dismissed or withdrawn, and leaves it when that happens on another device; the approving answer (role `primary`, set by `taos-notifyd`) stands last and alone is painted with the accent, and Enter on a question that has just arrived presses the refusing answer (role `danger`), else the first, never an approval; Copy puts a login code on the clipboard, and the code stays after its pop-up has gone; at rest `PillRest.qml` says what waits in Decisions, the number on the Decisions icon (`PillClient.waiting`): "Nothing needs you", "1 decision waiting", "N decisions waiting", "Not connected" when the number is unknown, "Locked" behind a lock screen; a press opens Decisions when something waits and the timer card otherwise; see the pilld README), 40 px default (`small`) capsule height, 14 px screen-edge gap (`TAOS_DOCK_GAP=14`), and bundled `Waves`, `Glass` and `Contrast` icon sets in `native/apps/icons/taos-sets/`. While `taos-dock` reports pill presence on a screen via `my.taos.DockPresence` (`PillOutputs`), `taos-bar` suppresses its floating OSD and `taos-toasts` suppresses toast popups on that screen. |
| `quicksettings/` : quick settings panel (`taosquicksettings_core`) | version 0; the QML panel (`QuickSettings.qml`, `Qs*`) and its C++ helpers (`QuickTools`, `QuickHost`, `registerQuickSettings`) moved out of the dock so any shell program can show them; the dock and others register the same singletons under `Taos.QuickSettings` (and the dock also keeps them under `Taos.Dock` where its own QML expects them) |
| `desktop-icons/` : `taos-desktop-icons`, Home, Trash and `~/Desktop` on the desktop with the rich menu | version 0 ([its README](desktop-icons/README.md): keys, menus, settings, CLI); started by the KWin profile; hidden while the desktop view (`common/desktopview.h`) is the overview; Properties shows sizes as "347 kB" |
| `toasts/` : `taos-toasts`, the toast surface (interactive notification popups) | version 0 (section below) |
| `common/` | theme loader, glass style, compositor blur/contrast (`glassregion.h` using `org_kde_kwin_blur_manager` v1 and `org_kde_kwin_contrast_manager` v2), and the shared app location model (`location.h`) used by the bar, the greeter, the overview, the launcher and the dock. KWin reads the blur region only when a new blur object is attached to the surface, so `GlassRegion` attaches a new one for every change of shape. A panel that draws its own drop shadow must cut itself out of it (see `Glass.qml`): `MultiEffect` also draws its source, and that solid copy hides the blur |
| `common/menu/` | `taos_menu_core`: DBusMenu client, model, caps and private-bus fake server. Its tests reuse the bar's D-Bus test fakes (`bar/tests/fakebus.h`), so they compile `bar/src/dbusutil.cpp` and add `bar/src` to the include path rather than linking the whole bar core. |
| `protocols/` | vendored Wayland protocol XML (ext-foreign-toplevel-list, ext-image-capture-source, ext-image-copy-capture, KDE blur and contrast) |
| `powermenu/` : `taos-power-menu`, Restart and Power off behind the phone's power key | version 0 ([its README](powermenu/README.md)), started by no session |
| `taos-shell-session` | session entry point and supervisor |
| `appgroups/` : `taos-appgroups`, app groups over Incus containers | version 0 (section below); the session-start health check never creates the host session directory |

## The bar (`taos-bar`)

A layer-shell surface (layer TOP, anchored top, left and right, 40 logical px
high, exclusive zone equal to its height, keyboard interactivity none,
namespace `taos-bar`), one per output. Bars are created and destroyed as
outputs appear and disappear.

Left to right: the **taOS** button (runs the launcher command, default `foot`,
as a detached process: a stand-in until the launcher exists); the name of the
focused window's app (`bar/src/appmenu`: the window list of the KWin window
bridge; "Desktop" when no window is focused; nothing for a private window, while
locked, while the lock state is unknown or without a bridge); then on the right
network state, volume, battery (only when one exists), date and clock.
The volume item takes the scroll wheel to change the output volume; that
handler is a plain WheelHandler (no hover state of its own), and the item's
hover feedback comes from the BarItem MouseArea.

Data classes (C++, exposed to QML as singletons in module `Taos.Bar`):

| Singleton | Source | Refresh |
|---|---|---|
| `Clock` | system time, locale aware, `HH:mm` and `ddd d MMM` | on the minute boundary (per second with `--seconds`) |
| `Network` | `/sys/class/net` operstate, `wireless` dir or `/proc/net/wireless`; virtual links ignored; wired wins over Wi-Fi | every 5 s |
| `Audio` | PipeWire through libpulse (`pipewire-pulse`), subscribed to server events; output picker lists live sinks and filters unplugged card ports/profiles | on events only, never on a timer |
| `Battery` | `/sys/class/power_supply`: `BAT*`, else the entry of type Battery (a phone); not the battery of a mouse; hidden when none | every 30 s |
| `Theme` | `<themes dir>/<id>/theme.json`, see below | once |
| `Launcher` | the command of the taOS button (on the phone `taos-home`, with `taos-launcher daemon --home` as the home screen under the apps) | on click |

On the phone (`--home`) the pinned grid starts with the phone's own apps (Messages, Decisions, Camera, Photos, Phone, SMS and so on;
a missing app leaves no gap), and All apps leaves out a short list of helper entries (`phoneHiddenIds` in `launcher/src/appmenu.cpp`),
which search still finds. Saved pins always win. Swiping up anywhere above the lowest 24 px (or tapping the All apps pill) slides up the
A-Z 4-column All apps drawer (`PhoneDrawer.qml`) over the dimmed home page, with a 48 px tap-and-drag letter rail and floating letter bubble
(`PhoneLetters.qml`) and a centred `"Back to the home page"` grab bar (`drawerGrab`) alongside pull-down-to-close from the top of the list.

### The Window menu
Every focused window has a **Window** menu in the bar: Minimise, Full Size (ticked while it fills the screen), Move
to Desktop, Move to Screen, Close Window. Close asks the program, which may ask about unsaved work or stay open. A
row the window does not allow is greyed and says why; so is a move when there is only one desktop or screen.

A program with no `Window` menu gets one, before `Help` if it has that. A program with its own `Window` menu keeps
its rows, with the bar's below a line. In taOS apps the bar's rows stand in place of the app's two (Minimise,
Maximise or Restore), which they include. No window, a window that asks not to be captured, or a locked screen: no
menu.

The actions go through KWin's `org_kde_plasma_window_management`, which only `taos-bar` is granted
(`native/kwin/grants/my.taos.bar.desktop`, `native/kwin/README.md`): `bar/src/appmenu/plasmawindows.cpp` (the
protocol, on a connection of its own), `windowmenu.cpp` (the rows), `appmenutitles.cpp` (where they stand). Without
the grant there is no Window menu of the bar's own. The phone session has none.

### App menus

The focused window's menus stand in the bar after its app's name (`bar/src/appmenu`).

| Kind of program | Menus of other programs off (default) | On |
|---|---|---|
| taOS apps | their menus, in the bar | the same |
| Qt and KDE programs on Qt 6.9 or older (Debian 13's own) | their own menu bar, in their window | in the bar |
| Qt 6.10 or newer on Wayland | their own menu bar, in their window | **no menu anywhere** (see below) |
| GTK and programs that export no menu | the menu under the app's name | the same |

The menu under the app's name holds About and Settings when the desktop entry declares them, Hide and Quit.

Two names, one object (`/com/canonical/AppMenu/Registrar`, interface `com.canonical.AppMenu.Registrar`):

- `org.taos.AppMenu.Registrar` is taOS's own name. taOS apps register there (`common/menu/menuexporter.h`); the
  bar owns it while the top bar draws menus.
- `com.canonical.AppMenu.Registrar` is the name other programs look for. The bar takes it only while "Menus of
  other programs too" is on. A Qt program asks once, at its start, whether that name has an owner, and if so
  drops its in-window menu bar. Qt 6.9 and older then register with the owner. Qt 6.10 and newer register only on
  X11; on Wayland they give the menu to KWin alone, which hands it on only to a program allowed to control every
  window (`org_kde_plasma_window_management`). The bar does not ask for that, so with the switch on those
  programs have no menu until the switch is off and they are restarted.

Which window a menu belongs to comes from the bus (the process of the connection) and the window bridge (the
process of each window), so only windows of this computer qualify (not app groups or containers). Menus of the
focused window's process that no window can be named for are offered inside the menu under the app's name, as
"Menus of <app>'s other windows", never as the window's own titles. Registrations are kept in
`$XDG_RUNTIME_DIR/taos-bar-menus.json`. A window that asks not to be captured counts as private: the bar shows
nothing for it.

Every taOS app gets File, Edit, View, Window and Help from the shared window (`Taos.Style` `TaosAppMenu.qml`);
an app adds its own through `TaosWindow.appMenus` and `menuTriggered(id)`. While the bar shows them the window
draws nothing for them; when the bar does not draw them (no bar, the setting off, a window it cannot match) a "..."
button in the title bar opens the same menus, by itself. The phone session has neither the bar's menus nor this
button. A window with the desktop's own frame (KWin) shows the button in a row above its page, a phone shows none. In a taOS app F10 or a tapped Alt goes to the first menu (Alt combinations are untouched);
Meta+F10 does it from any program.

In an open menu: Left and Right change menus (or open and close a submenu), Up and Down move, Enter runs a row,
letters jump, Escape goes one level back and then returns the keyboard to the window. The pointer moving along
the titles opens the neighbour.

A press is sent only when the window the row was drawn for is still focused. Limits on what a program sends:
24 titles, 200 rows a menu, 2000 rows, depth 5, plain text, icons by theme name only.

### Status icons

The bar is the status notifier watcher and host (`bar/src/tray`, `org.kde.StatusNotifierWatcher`). Icons stand after
the bar's own plugins and before the clock. A click runs the icon (or opens its menu where it only has a menu), a
right click or the Menu key opens the menu, a middle click is the secondary action, and an icon that asks for
attention has a dot (a "-symbolic" icon takes the bar's text colour); its name is read to assistive tech. An icon is gone as soon as its program leaves the bus. From
a program: at most 32 icons (8 a program), 64 characters of name, pictures up to 256x256, icons by theme name or a
checked theme folder, never a file path. Nothing is shown or pressed while the desktop is locked.

### Menu and icon settings, and the command

Settings > Desktop > Top bar, or `~/.config/taos/bar.json` (`globalMenu`, `foreignMenus`, `statusIcons`,
`statusOrder`, `statusNames`), followed live. With menus off, taOS apps take theirs back at once; a program that
already handed its menu over keeps it in the bar, because it cannot take it back before a restart. New icons are
added to the end of the order; when 64 are kept, the oldest one that is not running is forgotten. The same from a terminal or an agent, through the running bar (refused while locked):

    taos-bar menu list                       # JSON: app, serial, menus and their rows
    taos-bar menu press <serial> <row id>    # refused if another window has the focus since the list
    taos-bar menu focus                      # open the first menu on screen
    # Window rows: win.minimise|maximise|close, win.desktop:<id>, win.screen:<name> (The Window menu, above)
    taos-bar status list | menu <id> | press <id> <row id> | activate <id> | secondary <id>
    taos-bar prefs [set global-menu|foreign-menus|status-icons on|off | set status-order a,b]

A menu that fills itself only when opened can be empty on the first `list` or `status menu`; ask again. The phone
session has neither menus nor status icons.

### Theme

The person's choice is `~/.config/taos/appearance.json` (`{"theme","mode"}`, mode
dark, light or auto), changed live from the Appearance section of the Display
menu or with `taos-theme`; the bar, menus, overview, greeter and native apps
follow without restarting. Themes: the shipped taOS theme (id
`graphite`), plus any in `~/.local/share/taos/themes` and
`/usr/share/taos/themes`. Format, validation and the greeter's rules:
`common/THEMES.md`. `--theme` and `--variant` (or `TAOS_THEME`,
`TAOS_THEME_VARIANT`) override the file for that process. Colour changes
cross-fade over 150 ms, not under `--reduce-motion`.

### Flags

```
taos-bar [--height N] [--variant dark|light] [--launcher-cmd "<cmd>"]
         [--output <name>] [--theme <id>] [--reduce-motion] [--seconds] [--12h]
         [--safe-area "left,top,right"] [--version] [--help]
```

Environment: `TAOS_THEME_VARIANT` (dark, light or auto; default: appearance.json), `TAOS_REDUCE_MOTION=1`,
`TAOS_THEME_DIR`, `TAOS_BAR_SAFE_AREA="left,top,right[,scale]"` (room for a camera hole and round corners, in logical px, each 0 to 400;
the optional fourth value, 0.5 to 8, is the scale of the screen the three were measured at, default 2: the bar converts them to the real scale, also when
that changes while it runs, so the room keeps its size on the glass. On a phone sound is left out first, then the battery's number, when there is no room beside the hole;
the bar is then at least 64 high). One line is logged to stderr at start (version, outputs,
theme, height); later lines say when a bar is added to or removed from an
output. SIGTERM and SIGINT exit with status 0. The bar sets
`QT_QPA_PLATFORM=wayland` and `QT_WAYLAND_SHELL_INTEGRATION=layer-shell` itself
when they are unset, and removes the latter from the environment of processes
it launches.

## The login screen (`taos-greeter`)

A Qt 6 / QML application with a C++ backend that talks to greetd. It is an
ordinary fullscreen xdg-toplevel (not a layer-shell surface): greetd starts it
inside the `cage` kiosk compositor as the greeter user.

**Composition.** The wallpaper is drawn by the greeter (the same pick as the
session: default id of `index.json`, the dark or light variant, the file whose
orientation and aspect fit the output best), so the glass can blur it. When the
selected person's public appearance copy exists, their lock screen picture is
drawn instead of the default (see `common/THEMES.md`). Every
shipped wallpaper has the "taOS" wordmark rendered into the image at the exact
centre; the layout composes around it and never covers it (`LayoutMath` in
`greeter/src/layoutplan.cpp` holds the measured wordmark box per aspect ratio;
`tests/wordmark_check.py` compares screenshots with the wallpaper to prove the
wordmark is untouched). Above it: a very large light clock (24 hour by default,
`--12h` for 12 hour, tabular figures), the date, and, when a cache file exists,
a one line weather summary. Below it: a macOS style user selector (96 px round
avatars with the display name) and, once a user is chosen (immediately when
there is only one), a single pill shaped password field with an inline round
arrow, a spinner while greetd works, a Caps Lock mark, and one message line.
Bottom: hostname (left), Sleep, Restart and Shut Down (right; the first click
turns the button into "Restart?" for 4 seconds, the second one runs it).
Under the selected name a caption says "Account on this computer": it is the
computer's own account, not an email address or an online account. There is no
username field and no session chooser.

**Users** are found at run time: AccountsService over D-Bus (`ListCachedUsers`,
skipping system and locked accounts) when it answers with users, else
`/etc/passwd` (uid 1000 to 59999 with a real login shell; name from the first
GECOS field). Avatar: AccountsService `IconFile`, `/var/lib/AccountsService/icons/<user>`
or `~/.face` when readable, else a monogram on a gradient in the accent colour
family derived from a hash of the user name. No user name is hard coded.

**Keys.** Left and Right move between users, Enter or a click selects, Escape
(or a click on the background) goes back to the user row when there are several
users, Tab reaches the power buttons, Enter submits the field. Focus rings show
only once a key was pressed. Caps Lock is learned from the first key press.

### Flags and environment

```
taos-greeter [--demo] [--demo-users N] [--demo-otp] [--session-cmd "<cmd>"]
             [--variant dark|light] [--theme <id>] [--reduce-motion] [--12h]
             [--size WxH] [--version] [--help]
```

`--session-cmd` defaults to `taos-desktop-session`. `--demo` runs against a
built-in fake greetd (it speaks the real protocol on a private socket): the
password is `demo`, wrong ones fail after 600 ms, `--demo-users N` (1 to 6)
adds invented placeholder users, `--demo-otp` adds a second visible prompt
(code `123456`); the power buttons only echo in demo mode and the process
prints `demo: session start: <cmd> (user <name>)` and exits 0 after a login.
`--size WxH` opens a window of that size instead of going fullscreen.

Environment: `GREETD_SOCK` (set by greetd), `TAOS_THEME_VARIANT`,
`TAOS_REDUCE_MOTION=1`, `TAOS_THEME_DIR`, `TAOS_WALLPAPER_DIR`,
`TAOS_WEATHER_FILE` (default `/var/cache/taos/weather.json`),
`TAOS_GREETER_POWER_CMD` (replaces `systemctl`; run with `suspend`, `reboot` or
`poweroff`), `TAOS_GREETER_PASSWD` and `TAOS_GREETER_NO_DBUS=1` (user discovery
in tests), `TAOS_GREETER_DEBUG=1` (phase changes on stderr). Without
`GREETD_SOCK` (and without `--demo`) the screen shows a plain message and the
process exits 1 after 5 seconds, so a misconfiguration is visible and never a
black screen. With no users it shows "No one to sign in" and stays up so the
power buttons keep working. Motion (appear, spring selection, shake) is removed
by `--reduce-motion`, `TAOS_REDUCE_MOTION=1` or `motion.reduce` in the theme.
The cursor hides after 10 s of inactivity.

### The greetd contract

Frames are a 4 byte native-endian length and a JSON payload (greetd-ipc(7)).
`GreetdClient` runs: `create_session` then any number of `auth_message` rounds
(`visible` and `secret` are questions and surface as `promptRequested`; `info`
and `error` are shown as a message and acknowledged with a null response)
answered by `post_auth_message_response`, then `success`, then `start_session`
with the session command, then `success`, then the greeter exits and greetd
starts the session. After any `error` it sends `cancel_session` before
`authFailed` is reported, and a login can start again at once. Frames over
1 MiB, zero length frames, malformed JSON, unknown reply types, unsolicited
replies, a closed socket and a missing answer to `cancel_session` or
`start_session` within 20 s are fatal (the screen says so and exits 1). Waiting
for the user, and for PAM (fingerprint, touch key, lockout delay), is never
timed out.

### Weather (opt in, no network in the greeter)

The greeter never makes a network request. It reads
`/var/cache/taos/weather.json` and shows weather only when the file is under
3 hours old and well formed; otherwise nothing is drawn (no placeholder, no
error). `weather/taos-weather-cache` (POSIX sh and curl) writes that file
atomically from Open-Meteo current conditions. It does nothing, and exits 0,
unless `/etc/taos/weather.conf` exists. No location is ever guessed or looked up
from the IP address:

```
# /etc/taos/weather.conf
LATITUDE=0.0
LONGITUDE=0.0
PLACE=Example Town
UNITS=metric        # or imperial
```

Output fields: `place`, `temperature`, `units`, `code` (WMO), `is_day`,
`condition`, `icon`, `updated` (UTC, ISO 8601). `weather/wmo-codes.tsv` is the
single table both the script and the greeter are tested against.
`taos-weather-cache.service` and `.timer` (every 30 minutes) are shipped as
files and not installed by anything here. The service runs as the fixed
unprivileged user `taos-weather` (`taos-weather.sysusers`) with
`CacheDirectory=taos`, not as a dynamic user: a dynamic user's cache directory
lives under the root-only `/var/cache/private`, which the greeter's own account
could never read. Open-Meteo data is licensed CC BY 4.0 (see THIRD-PARTY.md).

### Putting it live

`greeter/taos-greeter-session` is the command greetd runs (cage plus the
greeter, with the Qt runtime pinned to `/opt/taos/qt`); `greeter/stage-qt-runtime.sh`
copies the part of a Qt installation the greeter needs (about 83 MB without
WebEngine, Quick Controls or QML tooling) into one directory the greeter user
can read. A machine whose GL stack does not work can set `TAOS_GREETER_SOFTWARE=1`
(Mesa llvmpipe; the Qt Quick software backend cannot draw the effects).

### What is stubbed or unverified

Tested only against a scripted greetd and the built-in fake one: real greetd,
real PAM (including fingerprint and one time codes), AccountsService on a seat,
the power actions and a physical keyboard's Caps Lock state are not exercised.
Keyboard layout switching is not shown (no cheap way to read the active layout).
The weather icons and clock use the Inter font from the system; if it is
missing Qt falls back to another sans.

### Tests

`ctest` runs the greeter unit tests (greetd client against a scripted
local-socket server, passwd parser, monograms, weather parsing and freshness,
WMO mapping, wordmark layout at four sizes plus seven more, wallpaper pick,
power confirm, and a contrast test that samples every shipped wallpaper under
the real glass and scrim numbers) and `weather/tests/test-weather-cache.sh`
(stubbed curl). `tests/e2e-greeter.sh` drives `taos-greeter --demo` under a
headless sway at 3840x1200, 3840x2160, 1920x1080 and 1080x2400 with `wtype`
and `grim`, and also a non-demo run against `tests/fake-greetd.py`.

## The window switcher and overview (`taos-overview`)

A daemon that stays hidden until asked. It owns one layer-shell surface (layer OVERLAY, all four
edges, exclusive zone -1, namespace `taos-overview`, exclusive keyboard while shown), on the output
of the focused workspace; the same binary is the client (`taos-overview switcher` and friends).

```
taos-overview daemon [--variant dark|light] [--theme id] [--reduce-motion] [--no-capture]
taos-overview switcher [--reverse] [--sticky]   open the switcher, or move its selection
taos-overview overview                          open the overview, or close it
taos-overview hide | commit | next | prev | left | right | up | down | status
```

The commands travel over a Unix socket, `$XDG_RUNTIME_DIR/taos-shell/overview.sock` (mode 600 in a
mode 700 directory). The client is plain POSIX code that runs before any Qt object exists, so a key
binding that execs it costs a socket write. `taos-shell-session` starts and supervises the daemon
next to `taos-bar` (default `TAOS_SHELL_COMPONENTS="taos-bar taos-overview taos-dock taos-frame"`).

**Switcher (Alt+Tab).** A glass panel with a row of live thumbnails in most-recently-used order, the
app icon on each and the title under it; the previous window is preselected. The first Alt+Tab opens
it. While the overlay owns the keyboard sway still matches its key bindings first, so every further
Tab (and Shift+Tab) re-runs `taos-overview switcher [--reverse]`, which moves the selection while it
is up; arrows, Q (close the selected window, `kill` over sway IPC), Escape (cancel) and the mouse reach
the overlay itself. Releasing Alt focuses the selection (`[con_id=N] focus`, which also changes
workspace). If Alt was already released when the overlay got the keyboard, it commits at once. `--sticky`
keeps the switcher up until Return or Escape (for scripts and tests). One window: shown alone. No
window: nothing is shown.

**Overview (Super tap).** Fades and blurs the desktop (swayfx `layer_effects`), packs the live
thumbnails of the current workspace in a Mission Control style layout (aspect ratios kept, one shared
scale, no overlap, reading order kept), with a strip of workspace miniatures on top (the windows'
thumbnails composed at their positions; click one to go there, the last tile makes a new workspace).
Hover lifts a thumbnail and shows its title; click focuses; Escape, or a second Super tap, closes;
typing filters by title, app or workspace across ALL workspaces; arrows and Tab move the selection and
Return focuses it.

**Desktops (spaces).** sway drops an empty workspace the moment it is left, so the strip is not read from sway.
The person's ordered list of desktops is kept in `~/.config/taos/overview-spaces.json` (per output, written
atomically; a damaged file is moved aside, never overwritten). A desktop only has a sway workspace while it holds a
window or is being looked at; entering an empty one creates it again; nothing is placed in sway to hold one open. The
sway workspace name of a desktop (its key) never changes, so desktop modes and the home of minimised windows keep
working across renames and reorders. What the person sees is the label: their own name, else "Desktop <position>".
A workspace sway has that is not in the list and holds windows is adopted at the end; a bare one sway starts on is
not (the person is taken back to their saved desktop). The same engine serves the strip's buttons and the command
socket, so an agent does what a person does: `taos-overview space list | add [name] | rename <n> [name] |
move <n> <to> | remove <n> | go <n> | move-window <window id> <n>` (positions are 1-based; removing moves the windows
to the next desktop, or the previous one, and the last desktop cannot be removed). In the overview: click a desktop to go
there, double-click its name (or F2) to rename, drag it to reorder, drag a window onto one to move it, the x on a
desktop removes it, the plus tile adds one. Digits 1 to 9 jump to a desktop while the search is empty (once there is
text, digits are text), Ctrl+arrows switch desktop and keep the overview open, Ctrl+N adds one. On a narrow or tall
screen the strip becomes a row of chips and a window closes with a swipe up. Icons and names are resolved with the
dock's matcher (`dock/src/desktopentry.cpp`: id, StartupWMClass, `X-taOS-AppId`, Exec, then the entry's name).
`tests/e2e-spaces.sh` drives all of it under a private headless sway (including a restart of sway and the daemon).

**Shortcuts list (`taos-overview help`, Super+Ctrl+Shift+H).** A themed panel of every keyboard shortcut and mouse
gesture, grouped (Windows, Desktops, Launcher and menu, Screenshots, System), searchable as you type, Up and Down
scroll, Esc or any click closes it. It is generated, not written: the daemon asks sway which config it loaded
(`get_version`), reads that file and every `include`, and turns each binding into words with the registry
`overview/resources/shortcuts.json` (a pattern on the command, a group, a sentence). A binding the registry does not
know is shown as written under "Other shortcuts" (your own keys keep working and show up). For the bindings the shell
ships, `tests/test_shortcuts.cpp` parses every sway snippet and fails when one has no description, so the list cannot
drift. An app can declare its own shortcuts in `<data dir>/taos/shortcuts/<app_id>.json`
(`{"title": "...", "shortcuts": [{"keys": ["Ctrl","S"], "text": "Save"}]}`); the focused app's come first. On a
narrow or tall screen it lists touch gestures instead of keys. The app menu's help entry runs `taos-overview help`.
`tests/e2e-help.sh` renders it under a private headless sway. The idea (a keybinding help built from the live bindings)
is inspired by Omarchy's, which is MIT licensed; nothing of it is copied.

**Window model.** Sway IPC over `$SWAYSOCK` directly: one `get_tree` at start, then the `window` and
`workspace` events patch the model (a title change patches one string; only structural events refetch,
after a 20 ms debounce). Most recently used order is kept from the focus events (one seat: sway has one
default seat here). Each window carries con_id, app_id (or X11 class), title, workspace, output, focused,
urgent, floating, geometry and `foreign_toplevel_identifier` (the exact field name in sway 1.12's
`get_tree`). Icons come from the app's `.desktop` file (`Icon=`, indexed on a background thread) through
the icon theme; without one the tile is a monogram in the greeter's avatar style.

**Live thumbnails.** A second Wayland connection on its own thread binds `ext_foreign_toplevel_list_v1`
(handles matched to sway windows by identifier), `ext_foreign_toplevel_image_capture_source_manager_v1`
and `ext_image_copy_capture_manager_v1`. Capture sessions exist only while the overlay is visible and are
destroyed when it hides; frames go through `wl_shm` buffers and are scaled down on that thread, so only
thumbnail-size images reach the GUI, which paints them as textures. The newest image of each window is
cached and shown at once on the next open. The rate is 15 fps for up to 4 thumbnails, 12 up to 8, then 8
and 5. Windows on other workspaces and covered windows are captured too (verified under sway 1.12).
dmabuf capture is a later optimisation: the session offers shm formats only to this client for now.

**Motion and accessibility.** Open and close are a 200 ms fade with a slight scale; selection moves
animate; everything is off under reduced motion (theme `motion.reduce`, `--reduce-motion`,
`TAOS_REDUCE_MOTION=1`). The overlay exposes the windows as a list ("Terminal: ~/src, workspace 2"),
announces selection changes, and everything works from the keyboard.

**Fail-safes.** The overlay owns the keyboard while up, so: it closes itself after 30 s without a key,
click or command (`TAOS_OVERVIEW_IDLE_MS` overrides); a watchdog thread exits the process if the GUI
thread stops beating for 6 s while the overlay is up (the compositor then drops the surface and the
supervisor restarts the daemon); `kill -9` leaves nothing behind, as the keyboard grab ends with the
surface (tested); a non-sticky switcher that never receives the keyboard hides after 0.8 s.

**Idle cost.** Hidden, the daemon has no timer and no capture session; the capture thread and the
watchdog sleep in `poll` and a condition variable. Sway events patch the model only.

**Installing the key bindings.** `overview/sway/40-overview.conf` goes to
`/etc/taos/sway.d/40-overview.conf` (the installed copy is `share/taos/sway.d/`):

```
bindsym Mod1+Tab exec taos-overview switcher
bindsym Mod1+Shift+Tab exec taos-overview switcher --reverse
bindsym --release Super_L exec taos-overview overview
bindsym Mod4+Tab exec taos-overview overview
layer_effects "taos-overview" blur enable; blur_ignore_transparent enable
```

`bindsym --release Super_L` was checked headless: it does not fire after Super+Return or Super+x (sway
runs a release binding only when no other key went down meanwhile). Not covered: a Super+mouse drag
(`floating_modifier`) followed by a Super release may open the overview; Super+Tab is the plain
alternative if that bothers. `tests/e2e-overview.sh` drives all of it under a headless sway (see its
header); the unit tests (`test_swaytree`, `test_windowlist`, `test_packing`, `test_ipc`) run in `ctest`.

## Overview desktop (`taos-overview-desktop`)

The desktop's second view: a board of live widgets (time and weather, what needs you, this computer, agents,
cluster, running apps, storage and backup, quick actions) on the desktop layer. The view (icons or overview)
is the top-level key `mode` of `~/.config/taos/desktop.json`, shared with the desktop icons layer and the
window engine. Switch with the bar's desktop view item, Meta+Alt+O, or `taos-overview-desktop toggle`.
Details, the file contract and the command line: [overview-desktop/README.md](overview-desktop/README.md).

## Building against a Qt prefix

```
native/shell/dev-build.sh <qt-prefix> <layershell-prefix> [build-dir]
RUN_TESTS=1 native/shell/dev-build.sh ...      # also runs ctest
```

`TAOS_EXTRA_CXX_FLAGS` passes compiler flags; on a Debian 13 host with Qt 6.12
(its private headers mention `struct wl_fixes`, a libwayland 1.24 type, while
Debian ships 1.23) use `-include shim.h` where `shim.h` holds `struct wl_fixes;`.
`-DTAOS_BUILD_SCENE=OFF` leaves the screensaver program out (it needs libOpenGL and `node`; the phone's bundle has neither).
Needs Qt >= 6.8 (Core, Gui, Network, DBus, Qml, Quick, Test) and LayerShellQt. LayerShellQt 6.6
added `Window::setScreen()` and `Window::setDesiredSize()`; a CMake compile probe detects which
API the found library has, so the shell builds against both the 6.6 the CI pins and the older
6.3.x the distribution ships (on 6.3.x those two calls are skipped and the surfaces fall back to
`QQuickView::setScreen()` + `resize()` before `create()`, which 6.3.x honours). Running needs
the Qt libraries and plugins on the library path: see `tests/dev-env.sh.example`.

Tests: `ctest` runs the Qt Test unit tests (clock formatting, network and
battery parsers over a fake sysfs tree, volume parser, theme loader) and
`tests/test-session.sh` (the supervisor, with a stub component).
`tests/e2e-headless.sh` starts a headless sway (never the physical seat), runs
the bar, asserts via `swaymsg` that the usable area starts at y=40 and is 1040
high (scale 1.5: 680 logical), checks hot-plugging an output, SIGTERM and the
absence of QML warnings, and writes `grim` screenshots for dark, light and
scale 1.5. See the script header for its environment.

## Notifications (`taos-notifyd`)

A UI-less Qt service (QtCore, QtDBus, QtNetwork) that owns `org.freedesktop.Notifications` on the person's
session bus (Notify, CloseNotification, GetCapabilities, GetServerInformation, NotificationClosed,
ActionInvoked; spec 1.2) and forwards every notification it accepts to the person's own controller with
`POST /api/notifications/os`, so anything that uses `notify-send` or the desktop interface lands in the
Notifications app. **Opt-in**: it is not in the default components, because it takes the notification bus name from
whatever shows them today. Its popups are `taos-toasts` (next section); run the two together. Enable them by adding
`taos-notifyd taos-toasts` to `TAOS_SHELL_COMPONENTS` (in `/etc/taos/shell.env`), or install with
`install-desktop.sh --with-notifyd` (which adds `taos-toasts` too when the build has it). Later installs and updates keep it when it is already in the
line (a person's choice is never undone); `--without-notifyd` takes it out. Once enabled, `taos-shell-session`
supervises it; the bus name is the single-instance lock (it never replaces another server: if the name is taken it
writes `idle` and the reason to `$XDG_STATE_HOME/taos/notifyd/status` and exits 0).

* **Never lost.** The notification is written to disk (file fsynced, renamed, directory fsynced) before
  `Notify` returns, in `$XDG_STATE_HOME/taos/notifyd/` (mode 0700, files 0600), and deleted only when the
  controller answers 200 with the route's JSON. One record is in flight at a time, oldest first, retried
  with backoff (1 s doubling to 60 s; `Retry-After` honoured on 429; 401, 403, 404, 5xx and a dead controller
  all keep the record). A 400, 413 or 422 moves the record to `rejected/` and raises a visible warning record. If the warning cannot be numbered (the id
  counter cannot be saved), the refusal is logged and `status` reports `rejected_unwarned` and a `warning`; the warning
  record is raised as soon as the counter works again.
  The client id is minted once at accept, so a retry after a lost answer stores one row. It is
  `n<install id>.<boot id>.<counter>`: the install id is random, made once per state directory, the boot id is
  random per run, so a wiped directory or a lost counter never reuses an id. A counter that cannot be saved fails
  the `Notify` call with a D-Bus error.
* **Bounded.** More than 500 pending non-critical records: the oldest 50 are dropped, but only after a
  critical warning record ("Some notifications were dropped") is on disk and full copies are appended to
  `dropped.jsonl`. Critical (urgency 2) records are never dropped; at 5000 pending records `Notify` fails with
  a D-Bus error, so the app sees it.
* **Credentials.** The shared desktop session file `$XDG_RUNTIME_DIR/taos/session` (owner only, 0600),
  read afresh for each attempt: its controller, exact User-Agent, session token and CSRF token. With no
  sign-in yet, notifications are buffered and sent once the person signs in.
* **Filters.** `TAOS_NOTIFYD_DROP_ENTRIES` (comma separated desktop entries or app names, empty by default):
  `Notify` from these returns normally and is not buffered (the phone sets the kiosk browser here: its web
  notifications already exist as controller rows, spec test N9). Transient notifications are not kept (there is
  shown by the presenter, not stored), but each one is counted in the `status` file (counts, never content); critical
  ones are kept like any other. Markup is removed from every text field, and the Notifications app shows app
  supplied text as plain text (`TaosText` defaults to `Text.PlainText`). A replace only applies to a
  notification the same bus connection raised in this run.
* **Lock rule** (`src/lockgate.*`, spec 7.8, test L8): `GET /auth/lock-state` with the console header; only
  the exact `{"locked":false,"session":n}` is unlocked, everything else is locked. `popupForm()` gives what a
  popup may show at the person's lock level. The phone shell is its user; the desktop toasts do not show over the
  KWin lock screen at all.
* **Presenter interface** (`src/presenter.*`): `my.taos.Notifyd.Presenter1` on `/my/taos/Notifyd`, what `taos-toasts`
  talks to. The daemon keeps the live set (shown and not yet closed, at most 256, oldest non-critical dropped first)
  and sends each notification to the ONE registered presenter as `Show(s json)`; `Hide(u id, u reason)` when it goes.
  The presenter answers with `InvokeAction(u id, s key)` (then `NotificationClosed(id, 2)` unless the `resident` hint
  is set), `Reply(u id, s text)` (the KDE `inline-reply` action and `NotificationReplied` signal) or
  `Dismiss(u id, u reason)` (1 expired, 2 dismissed). Only the registered presenter may answer, only with an action key
  the notification offered. The answers go to the app that raised the notification (a targeted signal, never a
  broadcast). The first presenter keeps its place while it is on the bus: another `Register()` is refused
  (AccessDenied), so no other session client can take over and read every notification; `taos-toasts` retries
  for a minute, so a restarted one gets in as soon as the old one has gone. `Register()` returns the live set, so
  a restarted toast surface picks up where it was. While a presenter
  is registered `GetCapabilities` says `actions body icon-static inline-reply`; without one, only `body`.
  `CloseNotification` closes only the caller's own notification: never another app's, nor a controller item.
* **Controller feed** (`src/controllerfeed.*`, `controlleranswer.cpp`, `controllerclose.cpp`, `controllerhttp.*`, `controllersession.cpp`, `ssestream.*`,
  `wsclient.*`): the controller's
  own notifications on the toast surface, as the signed-in person (the session file the native apps share, read
  again on every connect, so a new sign-in is picked up; the cookie, the exact User-Agent the session is bound to,
  and the CSRF token on writes, replayed once when the controller re-issues it).
  * The feed follows a change of account. The session file and its folder are watched (it is replaced by rename).
    When the session changes, both connections are closed and opened again with the new one. Toasts stay only if
    `GET /auth/me` gives the same user id on the same controller; otherwise, and on an install without ids, they are
    taken down with the list of conversations and the CSRF token, and late answers are ignored. With the file gone
    everything is taken down and nothing reconnects until it is back.
  * `GET /api/events/stream` (server-sent events, reconnecting with a doubling backoff up to a minute):
    `notification.added` rows become toasts that say `taOS controller` where an app's say `This computer`.
    Not shown: this computer's own rows echoed back (source `os:*`), repeats (by event id), and the stream's replay
    of what came before it connected (on the controller's clock, from its `Date` header; after a lost connection
    what came while it was lost is shown, at most the last 15 minutes of it).
  * A decision (`source` `decisions`, `data.kind` `decision`) is read first (`GET /api/decisions/{id}`): answered
    already, not shown; a pending `approve_deny` gets its options as buttons (an approving one filled, a refusing one in the
    danger colour; see the toasts section for the tick and cross), with the whole question as the text (the row
    carries only its first 120 characters; a text over 600 gets no buttons), and a button answers with `POST /api/decisions/{id}/answer {value}`. The session-only kinds
    (`memory_store_convert`, `node_signin_link`) and every other type get no buttons; a click opens Decisions.
  * `/ws/chat` (a small RFC 6455 client: Qt WebSockets is not in the Qt the desktop ships): it shows only chats you
    take part in (your user id from `GET /auth/me` is a member, or the conversation's `settings.owner_user_id`; an
    install without ids keeps the `user` member rule; while that is not known, nothing is shown). On an `unread_tick`
    for such a direct conversation with an agent (not agent-to-agent ones), the newest message (`GET .../messages?limit=1`)
    shows as one toast per conversation, titled with the conversation's name, with an inline reply that is posted
    with `POST /api/chat/messages`. The person's own messages and their per-conversation level (`muted`, or
    `mentions` without an @-mention) are kept. A conversation open in Messages gets no tick, so no toast.
  * A controller item closes when the controller has taken the answer; refused or unreachable, the toast comes back
    with the reason under its text (in the danger colour, named `error` in the presenter JSON so it does not count against
    the room the question is measured in), and stays answerable (even if it was dismissed while the answer was on its way).
    One decision is one toast, however many rows announce it. An answer refused with 409 because another device was
    first is not brought back.
  * **A question waits.** A decision's toast has no time limit: it stays in the pill, and as a toast on screens without
    the pill, until it is answered, dismissed or withdrawn. Everything else leaves after the person's normal time.
  * **Closed anywhere, gone here.** On `decision.answered`, `decision.withdrawn` and `notification.archived` (from the
    same stream; a controller without the last one simply never sends it) the toast and the pill item go and the bell
    row is marked read. The controller sends no event when a decision is replaced or when the stream missed one, so
    every decision shown here is read again each time the stream opens (and after a failed read), and a new decision
    closes the one it replaces (`parent_decision_id`). A read that fails keeps the question. A click opens Decisions at that item
    (`taos-decisions --item=<id>`; a pairing request's row as `--kind=device_pairing`, an access request's row too),
    `taos-messages --channel <id>`, or Notifications (through `launchApp`, as the dock does). Controller items never go to the buffer or back to
    the controller. `TAOS_NOTIFYD_CONTROLLER_FEED=0` turns the feed off.
  * **Open questions are fetched.** Each time the stream opens, `GET /api/decisions?status=pending` is read
    (`controlleropen.cpp`) and the person's own pending questions, the newest ten, are shown like new ones, with their
    bell row when there is one. So a question asked before sign-in, or during a gap longer than the stream replays, is
    not lost. One raised here once (also when dismissed) is not raised again while the daemon runs. An administrator is
    listed everybody's questions; other people's are skipped. An unreadable list is asked again.
  * Tested by `test_controlleropen`, `test_controllerfeed`, `test_controlleraccount`, `test_controllerwaiting` and the dock's `test_dockwaiting` (feed, pill and pop-up model together) against the shared fake controller (`native/testing/fake_controller.py` with the
    chat routes of `native/apps/messages/tests/fake_chat_controller.py`), which enforces the cookie, the User-Agent
    and CSRF as the real one does.
* **Not built yet:** dismissing in the Notifications app closing the notification in the sender (it needs a
  controller route for actions and a per-user event the daemon subscribes to), archiving the row on
  `CloseNotification`, and the `image-data` hint (raw pixels; a named icon or a file path is shown).

Logs carry counts and app keys, never titles or bodies.

## Toasts (`taos-toasts`)

The popups of the native desktop. A Qt Quick layer-shell surface in the overlay layer (namespace `taos-toasts`),
anchored to the corner the person chose, exactly as large as the stack of toasts (it reserves nothing and keeps
clear of the bar and the dock; nothing around the stack is covered or takes clicks) and unmapped while there is
nothing to show. It registers as `taos-notifyd`'s presenter (section above) and registers again whenever the
daemon (re)appears, so either can start first.

Each toast is one row, 440 px wide with rounded ends: a round 40 px picture, the title over the text (plain text
always) and what can be done at the right. On a narrow screen the card is the screen less 12 px on each side, and the
buttons go to a second row when the text would get under 150 px (on any width). The picture is the app's icon (a
theme icon name or an image path, never stretched; a picture that fills its square is cut round), the app's initial
when there is none, or "!" on a danger circle for a critical one, whose title is in the danger colour. All colour comes
from the theme. The app's name and where it runs are not drawn: a screen reader and an agent read them from the
card's accessible name ("<app>: <title>") and description.

* **Buttons** are 36 px pills with words (up to three of the app's). With nothing to press, the right side says how
  long ago the toast arrived ("now", "2 min").
* **Approve and reject.** A controller item whose answers are exactly one approving key (`approve`, `allow`,
  `accept`, `yes`) and one refusing key (`deny`, `reject`, `decline`, `block`, `no`) gets a round cross and a round
  tick instead of words, named and tooltipped with the answer's own label. The key decides, never the translated
  label, and an app's own actions are never drawn this way.
* **Nothing is approved unread.** A controller decision's answers (cross and tick, or words) show only while the whole
  title (2 lines) and text (4 lines) are on the card. Otherwise there is only **Open**, which opens the source. `taos-notifyd` gives a decision's toast the
  whole question, and no buttons at all when it is over 600 characters.
* **Reply** (when the app takes one) opens a field and a round Send button in a second row; Enter sends, Escape gives
  up and clears what was typed. The surface asks the compositor for the keyboard only when it holds it: a reply field
  is open, or the keyboard way has been asked for (`taos-toasts focus`, its key Meta+Shift+N on KWin, or an agent
  running the command). The newest card then takes the focus (Tab walks the cards and their buttons, Enter activates,
  Escape leaves), and leaving gives the keyboard back. The reply state (open, and what is typed in it) lives on the
  model per toast, so a new toast of the same app cannot wipe it or replace the card being answered, and a card with
  an open reply stays on screen even when more apps arrive than fit.
* **Hide** is a small round button with a minus at the card's top left corner, shown on hover or keyboard focus. It
  takes the toast away without answering it, as a sideways swipe and Escape do. (Without a pointer, swipe.)
* **Several from one app** are one card with a second circle behind the picture and an "N more" pill that opens the
  Notifications app. Past the on-screen limit a line says how many more wait and opens it too.

A click opens the source (the `default` action). The pointer over a toast, or keyboard focus in it, stops its clock
(at least 1.5 s are left once it moves away). A critical toast stays until it is handled; an app's own timeout (at
least 1 s) wins over the person's, `0` means until handled. Screen readers get each toast as an alert, and every
button works through the standard accessibility press action. Under reduced motion cards appear and leave without
animation. Not built: a progress ring (the `value` hint does not reach the toast model).

**Settings** live in `~/.config/taos/notifications.json` (or `$TAOS_TOASTS_CONFIG`); a running `taos-toasts`
follows the file live, and Settings > Notifications writes it.

| Key | Values | Default |
|---|---|---|
| `position` | `top-right`, `top-left`, `bottom-right`, `bottom-left` | `top-right` |
| `timeout` | seconds a toast stays, 2 to 60 | 6 |
| `maxVisible` | cards on screen at once, 1 to 8 | 4 |
| `dnd` | Do Not Disturb: nothing pops up except critical ones | false |
| `muted` | app keys (lower-case desktop entry or app name) that never pop up, critical included | [] |
| `outputs` | `primary` or `all` screens | `primary` |
| `apps` | every app that has notified (`{key: name}`), written by `taos-toasts` for Settings | |

Do Not Disturb and muting decide only what is drawn: the notification is already in `taos-notifyd`'s buffer, on
its way to the Notifications history. `taos-toasts get [key] | set <key> <value> | mute <app> | unmute <app> |
dnd [on|off] | apps` is the same thing from a terminal or an agent. `taos-toasts focus` sends the keyboard way to a
running surface (the key, an agent, or a script): it takes the keyboard for the cards and focuses the newest one.

Tests: `test_toastsettings`, `test_toastmodel`, `test_toastqml` and `test_toastlook` (the real QML), `test_toastmanager` (the surface
manager), `test_toasts_e2e` (with a real taos-notifyd on a private bus), all offscreen in ctest; and
`tests/e2e-wayland.sh`, which runs taos-notifyd and taos-toasts under a private headless compositor
(`TOASTS_COMPOSITOR=sway`, or `kwin` for `kwin_wayland --virtual` with software compositing and private KDE
settings) and checks the layer-shell traffic (maps for the first toast, unmaps after the last, follows a position change, grows with the
stack, a restart maps the live set). A hidden window never lays out its list, so the manager maps the surface
one pixel high when toasts wait and lets the stack size it. KWin answers only the first `set_size` with a configure
and then shows the surface at the size the client sets (sway configures every change); Qt resizes the window itself,
so both show the whole stack, and the e2e reads the size shown (the viewport), not the configure.

A controller item (`awaits_answer` in its JSON) that was answered (a button, a click, a reply) is quiet until
`taos-notifyd` hides it or shows it again: the buttons dim, its clock stops, and a second answer is not sent (the
controller can take a few seconds). An app's toast is never held: notifyd closes it after an action, or a resident one
stays answerable.

`toastshot <out.png> [--scene default|reply|critical|grouped|decision|decision-sent|dm-reply|board|board-reply|long|focus|refused] [--size WxH] [--theme id] [--light] [--position p]
[--wallpaper file]` (a build tool) renders toasts offscreen for design review.

**Not built yet:** a Do Not Disturb schedule, a right-click menu (it waits for the shared rich menu),
and clicking a toast that has no `default` action does nothing (it does not start the app).

## Session entry point: `taos-shell-session`

POSIX sh. `start` launches each component in `TAOS_SHELL_COMPONENTS` (default
`taos-bar taos-overview taos-dock taos-frame`) under a supervisor and returns; `stop` ends them using the pidfiles
in `$XDG_RUNTIME_DIR/taos-shell/` (it never signals by name); `status` lists
them (exit 0 all running, 1 a component gave up, 3 something stopped).
`screen-off` and `screen-on` are reserved: they print "not implemented yet" on
stderr and exit 0.

A component that exits non-zero is restarted after 1 s, 2 s, 5 s, then every
30 s (the schedule resets after a run of 60 s or more). After 10 failures
within 5 minutes the supervisor stops, logs that it gave up and leaves a
`<name>.gaveup` marker. A clean exit is not restarted. `/etc/taos/shell.env`
(or `TAOS_SHELL_ENV_FILE`) is sourced first, which is where a packaged Qt
prefix sets `LD_LIBRARY_PATH` and friends. `TAOS_SHELL_BIN_DIR` says where the
component binaries are (default: next to the script, then `PATH`);
`TAOS_SHELL_ARGS_TAOS_BAR="--height 48"` passes arguments to a component.

## Pairing a small device (`shell/pairing`)

When a small device asks to pair with your controller, `taos-bar` shows "Pair a new device" on the main screen: the
name the device gave, its type and address, and a large QR code. Scan the code with the device, then click
**Approve**. Approve stays inactive until the controller has seen the scan. **Deny** refuses the request; Esc closes the window, and the controller may show the request again
after a minute. A newer request takes the place of the one shown: the same device (name and address) asking again
just gets a new code, another device is announced with "This is a new request. The earlier one has ended.", and
Deny and Approve ignore presses for 0.8 s after the swap, so that a click aimed at the earlier request does nothing.

- After the scan two switches appear above Approve under "What this device may do", both off: "See your coding
  sessions" and "See your tasks". Approve sends the ones switched on as `device_rights`
  (`sessions:read`, `tasks:read`), and no field when none is on. Like Approve they can be read but not switched
  through the accessibility tree.
- A device without a camera gets a PIN instead: the dialog shows it large in place of the code ("Type this PIN on
  <name>"), then "PIN entered. Allow <name>?". Approve, Deny, lock and timeout work the same. Screen readers
  read the PIN out; it is the only number on screen.
- Answered somewhere else (the web, another desktop) it goes away by itself, with no message; only the place
  where the person pressed shows a result. Too many wrong tries, or a state this desktop does not know, show
  "Start again on the device." with one button, Done.
- After the window has gone, however it went, the bar keeps asking every ten seconds, so the next request
  appears even if its event is lost.
- Signed out, unlinked or refused: the window goes. The phone profile has no such window
  (`TAOS_DEVICE_PAIRING=off`).
- Nothing to set up: the bar uses the desktop's sign-in. It listens to the controller's event stream
  (`/api/events/stream`) and asks `GET /api/devices/pair-requests/active` when told of a request, at session start and
  after a reconnect. It answers with `POST /api/devices/pair-requests/{id}/decision`.
- Nothing is shown, fetched or sent while the desktop is locked (`org.freedesktop.ScreenSaver` on the session bus);
  it asks again after unlock.
- The dialog appears without the keyboard, so what you are typing stays in your window. Click it, or press
  **Super+Alt+P**, to use the keyboard: Tab moves between the switches, Deny and Approve, Return or Space presses,
  Esc closes. Deny has the focus first.
- Screen readers and agents can read every line and the state of both buttons. Approve has no press action in the
  accessibility tree and there is no command or IPC verb for it: approving is a person's own act. The text inside the
  QR code is not readable from the tree, the log or the clipboard.
- A desktop that reaches its controller over a connection it may not show the code on gets a sentence saying where to
  open taOS instead.
- The normal desktop install (`install-desktop.sh`) includes the dialog, which is part of `taos-bar`; only to swap the bar without signing out: `sudo native/kwin/install-pairing-dialog.sh <built taos-bar>`; back with
  `sudo native/kwin/install-pairing-dialog.sh back`.
- Test: `ctest -R test_pairing` (with `zbar-tools` installed it also decodes the drawn code at scales 1, 1.25, 1.5
  and 2 in dark and light), and `pairing/tests/test_pairing_kwin.py` runs the built bar in a real KWin.

## The panel pages (network, Bluetooth, sound, display)

One set of bodies, used by the bar's menus and by the dock's quick settings, so both look and behave alike. A panel is
392 px wide (a phone screen: the screen less 8 px on each side) with a 28 px corner radius (times the theme's radius
scale) and 16 px padding; a long list scrolls inside it, and a row that takes the keyboard is scrolled into view.

* **Top line** (`PanelHeader.qml`): back button (in quick settings, and from the bar's Bluetooth page), name, and the
  page's switch (Wi-Fi or Bluetooth).
* **Rows** (`MenuRow.qml`) are rounded tiles with a round icon, name and state; the chosen one has the accent tint, a
  filled icon and a tick.
* **Sliders** (`ThickSlider.qml`, `PanelSlider.qml` with the mute button on the fill) and **choices of a few values**
  (`Choice.qml`, one segmented control; values that do not fit one line become pills that wrap).
* **A control shows only when the machine has it.** Brightness needs a screen or backlight that can be set; scale and
  refresh rate need a compositor the display controller can set (sway). The desktop has no Night light switch yet; the
  phone's panel has one (next section).
* The bar has one network icon, so its network page has a "Bluetooth" row that opens the Bluetooth page.

## The phone's pull-down panel

`QsPhonePanel.qml` in `quicksettings/`, shown by the bar (`PhoneBar.qml`, `PhoneShade.qml`) in the phone profile only.
The first step has one row: Wi-Fi, Bluetooth, Quiet, Rotation, Sound. Pulled to its full height it adds Night light,
Dark, Screenshot and Lock, and the sliders for brightness and volume. A tile shows only when the phone has what it
switches. A tap switches; press and hold (Shift+Enter by keyboard, a control of its own for a screen reader) opens the
page of Wi-Fi, Bluetooth or sound inside the panel, and Back returns to the step it was opened from. Everything is read
again each time the panel comes out. A lock closes panel and page and drops a password that was being typed.

A list longer than the panel scrolls; pulled up past its end, or at the handle, it closes a step.

Two switches belong to KWin (`quickswitch.h`). A change counts when it can be read back, up to two seconds later;
otherwise the tile goes back and one line says so.

* **Night light** writes `[NightColor]` in `kwinrc` with `kwriteconfig6 --notify` (Debian: `libkf6config-bin`) and reads
  `org.kde.KWin.NightLight`. KWin's own `reconfigure` does not reach it, and its bus interface can only be read. On
  means warm at any time of day. Without `kwriteconfig6` or `busctl` there is no tile.
* **Rotation** is `kscreen-doctor output.<screen>.autoRotatePolicy.<never|always>`, read from `kwinoutputconfig.json`.
  The `kscreen-doctor` of Debian 13 (6.3) does not know that word and still ends with success. The phone session locks
  the rotation at its start, so the choice lasts until the session starts again.

## Sound menu and volume keys

The volume icon opens a panel under it (same window kind, look and keys as the
network menu; one menu at a time). Top to bottom: output volume with a mute
button on the slider; "Play through" with the Bluetooth switch: the outputs that are actually available, named for people ("USB
headset", "Headphones (Sony WH-1000XM4)", "Monitor speakers (HDMI 2)",
"Speakers", "Line out (rear jack)") with a tick on the current one; a mode
choice where it matters ("High quality music" or "Headset with microphone"
for Bluetooth, analog or HDMI on one card); then the microphone with its
volume and mute, a live level meter, and the input list; last "Pair a new
device". The icon shows none
(no output), muted, or one to three waves.

Backend: libpulse, which PipeWire serves through `pipewire-pulse` (Debian's
`pipewire-audio` pulls it in with WirePlumber and the Bluetooth plugin). It
runs on its own libpulse thread and changes arrive from `pa_context_subscribe`
events (sinks, sources, cards, streams, server): there is no polling and
`wpctl` is not used. Unplugged ports and unavailable card profiles (the empty
HDMI outputs of a graphics card) are hidden. Choosing an output sets the
default and moves the streams that are already playing. The level meter is a
peak-detect record stream that exists only while the menu is open. If the
sound server is not running the menu says "Sound is not available on this
computer" and the bar retries every 3 s until it appears; that retry timer
runs only while disconnected.

Keys: `taos-bar volume up|down|mute|mic-mute` (also `taos-bar mic-mute`) talk
to the running bar over `$XDG_RUNTIME_DIR/taos-bar.sock` (`TAOS_BAR_SOCKET`
overrides) and the bar flashes the level at the bottom centre of the main
screen. Steps are 5 points and never go above 100%. Bind the keys with
`sway/50-taos-audio-keys.conf`. `TAOS_BAR_PULSE_SERVER` points the bar at
another sound server (tests, demos). `TAOS_BAR_OPEN_MENU=network|audio` opens
that menu two seconds after start (screenshots).

Scrolling the wheel over the volume icon changes the output volume directly
(vertical wheel only; horizontal wheel events are ignored). The icon's own
`BarItem` MouseArea carries the hover feedback; the `WheelHandler` is a plain
wheel listener and declares no hover property of its own.

A volume change the person makes (keys, wheel, slider, unmute) plays a short sound at the new level
(`sounds/README.md`): silent when muted, at most one per 80 ms from the keys or the wheel, and switched off with
Settings > Sound > "Play feedback when volume changes" or `taos-sound`. `install-desktop.sh` installs `taos-sound`
and the theme in `/usr/local/share/sounds/taos`.

Tests: `test_audiostate` (naming, filtering, profile choices, from written-out
data), `test_audio` (the controller against a recording fake), `test_baripc`,
and `test_pulsebackend`, which starts a private PipeWire, WirePlumber and
pipewire-pulse in a temporary runtime directory and is skipped when those
tools are not on PATH; its system sound tests start a private PulseAudio with a
null sink instead, and are skipped without `pulseaudio`, `pactl` and `parec`. `tests/qmlshot.cpp` renders the bar and both menus with
fake data to a PNG (offscreen, software renderer; no shadows there).

A screen that reports no physical size (a phone panel) has no recommended scale: `taos-bar` and `taos-display` keep the
scale the compositor chose (sway only: on KWin the bar leaves the scale alone, and KWin keeps its own).

## Bluetooth headphones and speakers (`shell/bluetooth`)

The sound menu lists under "Play through" the
paired headphones, headsets and speakers above the wired outputs, each shown once (connected first;
Enter connects, or makes a connected one the sound output; Delete disconnects),
and a Bluetooth switch. A Bluetooth output is not repeated in the output list.
The device that is playing opens with its details under its row (the chevron
opens and closes them): Music or Calls (A2DP or HFP) as one segmented choice.
Extras for particular devices are not in the core: a plugin whose
`audio.device` matcher takes the device adds its section under the device's
row (see `plugins/README.md`; the first is AirPods, `../plugins/org.taos.airpods`,
offered in the Store and installed per person).

"Pair a new device" is the only time the bar is the BlueZ pairing agent: it
registers the agent and looks for devices until Done (or the menu closes).
Pairing questions (code to confirm, PIN, permission) are answered in the menu,
and the focus starts on Cancel, so Return never pairs by accident.

Agents and scripts use `taos-bluetooth`, over the same BlueZ client:

    taos-bluetooth list [--nearby] [--seconds N] [--json]
    taos-bluetooth pair <address|name> [--yes] [--pin CODE]
    taos-bluetooth connect|disconnect|forget <address|name>

`taos-bluetooth pair` answers only the device it was asked to pair; any other
device that asks while it runs is refused. It prints the pairing code first,
then asks at a terminal; `--yes` accepts that printed code without asking.
Names a device chose for itself are printed without control characters.

Tests: `bluetooth/tests/test_btcli` (the command run as a program against a
scripted BlueZ on a private bus) and `test_audiomenu` (the sound menu driven
with the mouse and keyboard); `bar/tests/test_bluezclient` and `test_audio`
for the engines underneath.

### Error messages in the bar menus

A failed action is explained in a note at the menu (`ErrorNote.qml`, the same in
the sound, network, display and plugin sections). Its close button ("Dismiss",
reachable with Tab; Enter or Space) or a click on the note removes it. A note
about connecting also goes by itself once the thing works: a Bluetooth device
connects, NetworkManager joins the network, or the device can play sound. A
Bluetooth Connect that BlueZ answers with an error keeps the row on "Working…"
for 2.5 seconds and looks again before saying anything, because the device often
connects by itself in that time; "already connected" counts as connected. Notes
about other devices or other actions stay.

## Network menu (Wi-Fi, Ethernet, Bluetooth)

Two pages, each with its switch at the top: Wi-Fi (with Ethernet) and Bluetooth (your devices, then what is nearby).
Clicking the network icon opens a frosted panel under it (a layer-shell surface
on the OVERLAY layer covering the output, so a click outside, or Escape, closes
it; Tab and the arrow keys move between rows, Enter or Space activates, Delete
forgets or disconnects). It talks D-Bus from C++ (QtDBus), never through
`nmcli` or `bluetoothctl`, and everything is signal driven: nothing polls while
the menu is closed, and the scan, discovery and the Bluetooth pairing agent
run only while it is open.

| Section | Backend | Shows |
|---|---|---|
| Wi-Fi | NetworkManager (`org.freedesktop.NetworkManager`, system bus) | on/off switch (visible and disabled when the hardware switch is off; a card NetworkManager does not run shows "Connected to <name>" with no switch or list), current network first with a tick, others by signal, padlock on secured ones, saved ones can be forgotten, "Other network..." for hidden SSIDs, password asked in a pill field and sent only over D-Bus |
| Ethernet | NetworkManager, one row for each cable port (`NmClient.ethernetPorts`) | every port has its own on/off switch, a separate target from its row: state is "Connected, <address>", "Not connected" (cable in, no address), "Cable unplugged" or "Off" (only when switched off). A port NetworkManager runs: off sets `connection.autoconnect=false` on its profiles (adding one when it has none) and disconnects, so it stays off after a restart. A port's profiles are those bound to it by name or hardware address; one bound to nothing counts for the port that runs it (or the only port) and is bound to that port by name when another port would take it. A port it does not run: `pkexec /usr/sbin/taos-network port-off IFACE` / `port-on IFACE`. Turning off the only working connection asks "This is your only connection. Turn it off?". Neither face says who runs a port. Without NetworkManager the cable's state is shown from `/sys/class/net`. |
| Bluetooth | BlueZ (`org.bluez`, system bus) | on/off switch, paired devices with connected state and battery, "Nearby" while discovering, pair; passkey confirm, PIN and permission requests are answered in the menu (a BlueZ `Agent1` registered while the menu is open) |

The menu needs NetworkManager and BlueZ running. Without NetworkManager it
checks `/sys/class/net/*/wireless` and says "Wi-Fi is not set up on this
computer yet. Run the taOS update to finish it." when a wireless adapter is
present, or "This computer has no Wi-Fi adapter" when none exists (never
"not available" when an adapter exists). `NmClient.reason` reports `ok`,
`service_missing`, `no_adapter`, `hardware_off`, `off`, or `external`. When a
link is run by something else (state 10) or NetworkManager is absent, the bar icon
and the texts read the kernel's own state so a live link never reads as offline. A
5 s timer runs only while such a link exists or NetworkManager is absent. Passwords, PSKs and
link keys are never logged; BlueZ keeps the link keys itself.

Permissions (Debian 13, NetworkManager 1.52): scanning and the Wi-Fi switch are
allowed for the active local user; saving a connection needs
`settings.modify.system`, which Debian's polkit rule grants to local active
sessions of members of `sudo` or `netdev`. Anyone else gets "This account is
not allowed to join Wi-Fi networks on this computer". BlueZ has no polkit
policy. The compositor does not blur behind layer surfaces, so the panel tint is
denser than the greeter's (`MenuPanel.qml`, `tintAlpha`).

Tests: `test_nmclient` and `test_bluezclient` run the real clients against fake
NetworkManager and BlueZ services on a private `dbus-daemon --session` started
by the test. `TAOS_BAR_DBUS_ADDRESS` points the bar at such a bus (demos).

## Display (scale, refresh, native resolution)

`taos-display` (`display/`) keeps every output at the monitor's own shape and
speed and scales the interface instead. The bar's monitor icon opens the menu.

**Native mode.** The resolution is the monitor's preferred one, at the highest
refresh offered at that resolution. A bigger non-preferred resolution (a
3840x1200 ultrawide also lists 3840x2160) is never chosen. sway 1.12 does not
say which mode is preferred and does not report the panel's physical size (its
`get_outputs` has neither field; checked in the pinned swayfx 0.6.1 source), so
both come from sysfs: the first line of `/sys/class/drm/card*-<connector>/modes`
(the kernel lists the EDID's preferred mode first) and the EDID in `.../edid`.
A `preferred` flag in the JSON wins when a compositor provides one. With no
information at all the running resolution is kept (highest refresh there).

**Scale.** Presets 100, 125, 150, 175, 200 percent, applied live with
`output <name> scale <v>` and saved at once; spoken as "Scale 125 percent".
Fractional scales are crisp for Qt and GTK4 apps; X11 (XWayland) apps are scaled
up, and the menu says so only while such a window exists. The recommended scale
aims for about 125 logical dpi (the 110 to 140 band), rounds to the nearest
preset and never goes below 100%; an unknown or implausible physical size gives
100%. The 3840x1200 ultrawide (about 43 inch) comes out at 100%.

**Keep this setting?** A mode or refresh change is applied, read back, and then
the menu asks for confirmation. It goes back by itself after 10 seconds, on
Escape, or on a click outside. The check does not trust swaymsg's exit code: the
output is read back, twice, and a mode that did not take or that blanked the
output is undone at once. A mode that failed or was turned down is not offered
again this session (so the output events a change causes cannot loop). Scale
changes need no confirmation.

**Where it lives.** `~/.config/taos/sway.d/20-display.conf`, generated, written
atomically (temp file, fsync, rename) and only when the content changes, keyed
by `make model serial` (what `output "<id>"` matches) and not by connector, so
the settings follow a monitor to another port. Entries of monitors that are not
plugged in are kept. `/etc` is never touched.

**Session.** `exec_always taos-display apply` (sway/45-taos-display.conf) applies
the saved settings and the recommended scale for a monitor seen for the first
time. A first-run mode change is left to the bar, which subscribes to sway's
`output` events, applies on hotplug and asks the Keep question; `taos-display
apply --now` applies it at once with the same verify and undo, for a session
without a bar. Also: `taos-display status`, `taos-display scale <output>
<percent>`, `taos-display watch`, `taos-display brightness [percent]` (see
"Dock status island and Quick settings").

Tests: `test_displaymodel` (mode choice from fixture `get_outputs` JSON: the
ultrawide, a laptop panel, two outputs, no preferred information; scale from
physical size; sysfs and EDID), `test_displayconfig` (writer: keys, quoting,
atomic, idempotent), `test_displaycontroller` (a scripted compositor: revert on
refusal, on a mode that is ignored, on a blanked output, the 10 second trial on
a fake clock, scale commands, hotplug echo, the real `swaymsg` runner and the
output watcher). Menu renders with fake data: `qmlshot display out.png
[--fixture two.json] [--confirm] [--xwayland] [--set-scale 1.1]`; `test_panels` (the real `DisplayMenu.qml`:
brightness and the segmented choices). `qmlshot net|bt|audio|display out.png --mock` draws the panels with the made-up
house of the approved picture.

## Stubbed or not done yet

No focused-window name or group chip (the slot is reserved), no real launcher, no blur (the compositor does not blur behind layer
surfaces), `screen-off` and
`screen-on` are not implemented, and the bar is not hidden for fullscreen apps.

Display, not verified on a real compositor: the real `swaymsg` against a live
sway (only a scripted one is tested), whether the menu survives the output
reconfiguration of a mode change, XWayland detection on a real tree, the
keyboard path in the real layer surface, and that 120 Hz over the owner's cable
really lights up (the Keep question is the safety net). No arrangement editor;
monitors with the same make, model and serial share one setting.

## App groups (`taos-appgroups`)

App groups run a set of apps in one Incus container with one set of session sockets: a `wl-<id>` Wayland
device and a `pa-<id>` audio device per session, both listening under the host session directory
(`/var/lib/taos/session`), never under the container's `/run` (a proxy listening under `/run` dies with the
container's tmpfs, which is how a reboot once took a group's Wayland socket). The creating session and its
runtime dir are recorded per container under `sessions/`; a launch removes a device only if its own session
made it and the socket is verifiably missing. `taos-appgroups health` is the session-start check: it re-applies
the devices a reboot took, the Wayland one always and the audio one when the group holds the audio grant. The desktop session
runs it at start (`taos-kwin-session`), so a reboot heals the groups without a person doing anything. See
[`appgroups/README.md`](appgroups/README.md).

## Dock (`taos-dock`)

The application dock: a layer-shell strip with pinned apps, running apps and minimised windows. Settings
live in `~/.config/taos/dock.json` (`position` bottom|left|right, `attached`, `autohide`, `size`
small|medium|large or 20 to 64, `magnify` true|false or 0 to 100, `hideInTiling` (default true), `minimiseIntoIcon` (default false), `previews` (default true), `previewPictures` (default true), `previewDelay`
(0 to 2000 ms, default 450), `pinned`, `outputs` primary|all, `gap`, `zones`,
`zoneStyle`) and a running dock follows the file live.
`taos-dock get|set <key> <value>|pin <id>|unpin <id>|list` edits it. Apps come from `.desktop` files; a window
belongs to an app by its app_id (file id or StartupWMClass). Every item knows where its app runs, derived from all
four X-taOS keys exactly as the launcher does (`taos::locationRawFrom` in `common/location.h`: X-taOS-Location, else
X-taOS-AppGroup, X-taOS-ContainerApp, X-taOS-WebApp, else the host). The tooltip and the accessible name name it when it is not empty.
The tooltip is two lines: the app's name, with the location below it, smaller and in the theme's secondary text colour
("Chromium" over "internet-apps", "Mail" over "Web"; a host app's tip is one line; a minimised cell is its title over the
location; the taskbar button its "Name: Title" over the location). The models carry the two lines as the `tooltip` and
`tooltipDetail` roles; a tip with no location (a host app, unknown, or the Apps cell) stays one line. The accessible name keeps one
string ("Chromium (internet-apps), not running"), and a non-host item, or one whose name another item shares, carries a corner letter
(G group, C container, V vm, R remote, W web, H host). The KWin bridge gives every window its place
(`location` in `taos-window list --json`), read from the window's
process: "host"; "app-group:<name>" for an app-group window (its pid is the container runtime's socket proxy, and
the group is the container on the proxy's listening side); "container:<name>" for another container; "" when it
cannot be read, which is never taken to mean this computer. With a known place a window pairs only with a
launcher of that place (`DesktopIndex::matchWindowWithSandbox`), so the same app installed on the computer and
in a group gives two dock items, each with its own label, pin, unpin and "New window". A window of this
computer also pairs with a web app's launcher, which is a browser window of this computer. A window whose place
has no launcher for it shows its program name with that place, and cannot be pinned. With an unknown place (the
sway engine, or a bridge that cannot read the process) a window pairs by StartupWMClass and `X-taOS-AppId` as
`DesktopIndex::matchWindow` does, preferring the app-group entry; if it matches nothing it shows its bare name.
`dockshot --scene tip --app <key> [--apps dir]` renders a hovered tip.
Minimised state lives in the compositor (the sway
mark `taos_min_<conid>`); the dock keeps none, so a restarted dock rebuilds from the window list. The window
engine behind it is `SwayEngine` (a fallback to be replaced by `taos_window_core`) or, with
`TAOS_DOCK_ENGINE=cli`, the `taos-window` tool. Include `sway/47-taos-dock.conf`. The six native apps (Activity, Notifications, Decisions, Settings, Agents, Messages) are
installed with `native/apps/install-apps.sh <prefix>` (binaries, wrappers that source `/etc/taos/shell.env`,
`.desktop` files and icons).

**Window controls (right click on a running app, or on a Workbench taskbar button).** One list, built in one place
(`DockModel::windowControlRows`), used by the menu of an app with one window, by the submenu of each window of an app with
several (`Activity` > `Minimise`, `Maximise`, ...), and by the Workbench taskbar button's menu:

| Row | Engine command | Notes |
| --- | --- | --- |
| Minimise / Restore | `taos-window minimise` / `restore <id>` | Restore for a minimised window |
| Maximise / Restore size | `taos-window maximise <id>` / `restore <id>` | fills the usable area (bar and dock excluded), not fullscreen; waits for a window that is minimised |
| Full screen / Exit full screen | `taos-window fullscreen <id> on` / `off` | sway's real fullscreen; the container is never resized by us |
| Bring here | `taos-window bring-here <id>` | onto the focused workspace, centred, at a size that fits (comes back from minimised too) |
| Reset size | `taos-window reset-size <id>` | default size for the screen, centred on its own workspace; off for tiled windows |
| Move to space > | `taos-window move-to-space <id> <space>` / `new-space <id>` | the spaces come from `taos-window spaces --json`; the window's own space is ticked |
| Close | `taos-window close <id>` | |

The dock only calls the engine; every geometry rule lives in `native/shell/window`. An engine that cannot do a verb (the built-in
`SwayEngine` fallback) says so on stderr and does nothing. Keyboard: Menu key (or Super+D, then the arrows and Menu) opens
the menu of the focused item; Up and Down move, Right or Enter on a row with a chevron opens its submenu (Left or Escape
closes it, Escape from the first panel closes the menu), Enter runs a row. Labels match the title bar buttons and the
frame's window menu: Maximise, Full screen. `dockshot` (`--scene menu|taskbar-menu`, `--windows single|several`, `--sub`, `--light`)
renders them offscreen.

**Window previews.** Resting the pointer on an app (or a minimised window) with open windows shows one glass panel
after `previewDelay`, in place of the tooltip: a card per window with its picture, title and, for a window that does
not run on this computer, its location. A close button shows on the card under the pointer or the keyboard. A click
brings the window to the front (a minimised one comes back), a middle click or the button closes that window only, and
closing the last one closes the panel. Pointing along the dock changes the panel at once. The way from the icon to the
panel does not close it; leaving both closes it after 300 ms. A click, a drag, a menu, Quick settings, Customise or a
focused full-screen window shows no panel, and an auto-hiding dock stays while one is open. Many windows fold into rows
(into columns beside a side dock) and then scroll. Keyboard: Super+D, move to the app, press the arrow away from the
screen edge (Up for a bottom dock, Right for a left one, Left for a right one); arrows, Home, End and Tab walk the
windows, Enter or Space chooses, Delete, Backspace or Ctrl+W closes the window, Escape goes back to the app. Every card is a
button with the whole title as its name (`dock-preview:<window id>`, `dock-preview-close:<window id>`). Settings >
Dock, or `taos-dock set previews false` / `taos-dock set previewDelay 800`; a missing or broken value means on, after
450 ms. Under "Show window previews" the switch "Live pictures of the windows" keeps the panel but turns the pictures off:
the cards then show the app's icon and the window titles and the dock never asks KWin for a picture. Agents act on windows
with `taos-window list --json`, `focus <id>` and `close <id>`.

Pictures are stills from KWin (`org.kde.KWin.ScreenShot2.CaptureWindow`), taken one at a time while the panel is open
and every 2 s after, kept in memory at most 440x264 and dropped when it closes or the screen locks; none is written or
logged. With "Live pictures of the windows" off no picture is asked for at all, even while the panel is open. KWin 6.3.6 can lose the last 16 KiB of a
picture on a full pipe; the rows that came are kept. Closing the panel also hands its freed memory back (`malloc_trim`).
A lock counts from the moment it
begins (`org.kde.screensaver` `AboutToLock`, `common/lockwatch`). A locked screen, or a lock state that cannot be read (`org.freedesktop.ScreenSaver`, so also a session without
one), shows no panel. A window that asks not to be captured (KWin versions with `excludeFromCapture`) shows its app
icon, and so does every window when there is no picture. KWin answers the dock because of its grant file
(`native/kwin/grants/my.taos.dock.desktop`; limits and what is not proved in `native/kwin/README.md`); the sway session
has no such interface.

**Zones.** The dock is four zones on one layer surface per output, in an order the person chooses:

| Zone | Holds | Items |
| --- | --- | --- |
| `system` | the desktop's own controls | `apps` (the app menu, `taos-launcher toggle`), `search` (`taos-launcher show`), `overview` (KWin's Overview through kglobalaccel, else `taos-overview overview`; `TAOS_DOCK_OVERVIEW_CMD` overrides), `notifications` (opens Notifications, with an unread badge) |
| `pinned` | the pinned apps (`taos-dock pin`/`unpin`) | the `pinned` list |
| `open` | running apps that are not pinned, then minimised windows | the window list |
| `custom` | widgets | `downloads` (opens the Downloads folder; the tooltip shows the count and the newest file, no badge: a count of every file would sit there for good), `clock` |

`metrics:disk` and `downloads` open the file manager: the Files app of taOS when it is installed, else the one set for
folders (editors that also claim folders are skipped). Without any, a notification says so. `metrics:cpu` and
`metrics:memory` open Activity.

`dock.json` keeps them as `"zones": [{"id": "system", "show": true, "items": [...]}, ...]`. With no `zones` key the
dock shows the four defaults (System with the live activity and Quick settings, Custom empty) and writes nothing; the first zone edit
writes the key. A hidden zone is not drawn, and an empty zone (Custom with no items, Open with nothing running) is not
drawn either. A hidden Pinned zone sends running pinned apps to Open, so no window loses its icon. A pinned
Notifications app (`my.taos.notifications`) is the bell: it carries the unread badge and count, and the System zone's
Notifications item steps aside, so there are never two bells (with the Pinned zone hidden the System item returns).

`zoneStyle` is how the zones look: `pills` (each zone its own glass pill, the default), `dividers` (one strip, a
hairline between zones) or `gaps` (one strip, a gap). `theme` (the default value) means the theme's
`layout.dockZones` decides (THEME-FORMAT.md), and pills when the theme says nothing; a value of the person's own wins.
A theme's cells mode keeps its cells and splits the zones by a gap. On a left or right dock the pills stack.

Agent and terminal paths, one per action:

```
taos-dock zones [--json]              # each zone: id, on/off, items (JSON adds labels and the items it can take)
taos-dock zone show|hide <zone>
taos-dock zone move <zone> <position>  # 0 = first
taos-dock zone add <zone> <item> [position]   # system: apps search overview notifications; custom: downloads clock
taos-dock zone remove <zone> <item>
taos-dock set zoneStyle theme|pills|dividers|gaps
taos-dock set zones "system pinned -open custom"   # order and on/off in one line, what `get zones` prints (- hides)
taos-dock activate <key>               # runs an item: system:search, custom:downloads, my.taos.files, ...
taos-dock activate metrics:agents      # opens the agents panel (below, "Dock agents panel")
taos-dock activate metrics:limits      # opens or closes the AI limits panel (below, "Dock AI limits island")
taos-dock limits [--json]              # what is left of each AI plan
taos-dock menu                         # opens the dock's own menu (below)
```

Pinned and Open take no `zone add`: pin and unpin apps instead. `activate` and `menu` go to the running dock through
its socket (`$XDG_RUNTIME_DIR/taos-shell/dock.sock`, which also takes `reveal`, `hide`, `toggle`, `focus`).

**Two menus.** A right click on an app icon gives that app's menu: its windows, window controls, New window, Pin or
Unpin, Quit. New window shows when the app's launcher file has a New Window action (running or not, whatever else the
file says), and otherwise only while the app is running and its launcher file does not say SingleMainWindow (kitty,
foot: the dock starts it again from its launcher line). A container app marked single-window in its manifest, such as
ComfyUI, gets that line. The app menu never carries dock options. The dock's own menu is on a right click of empty dock
space or the gap between two zones, on Ctrl+Menu (or Ctrl+Shift+F10) while the dock has the keyboard, and on
`taos-dock menu`: Zones (a switch per zone), Zone style, Position, Size, Magnify icons, Hide automatically, Customise
the dock. A System or Custom item's own menu is Open and Remove from Dock.

**Keyboard.** Super+D gives the dock the keyboard (`taos-dock focus` over the socket). Left and Right (Up and Down on a
side dock) move through every item and cross zones; Ctrl with an arrow, or Page Up and Page Down, jumps to the first
item of the previous or next zone; Home and End go to the ends; Enter or Space runs the item; Menu or Shift+F10 opens
its menu; Escape gives the keyboard back. Every item has an accessible name ("Notifications, 3 unread", "Downloads,
4 items, newest report.pdf", "Overview, show all windows and desktops"), the button role (the clock is static text
with the time), its zone as the description, and a stable `objectName` (`dock-item:<key>`; pills are
`dock-zone:<id>`).

**Customise the dock.** One screen over the dock in edit mode, opened from the dock menu's "Customise the dock", from
Settings > Dock, or with `taos-dock customise`. It replaces the old dock settings panel.

Each section of the dock gets a dashed outline and a minus. Drag a section to move it; the others make room and
`dock.json` is written once, on the drop. "Add a section" lists what is away: click one to put it back, or drag it to
the place you want on the dock. While the screen is open nothing on the dock starts or opens, magnification is off, and
window changes are applied when it closes. A section with nothing to show (no music playing) is still there, so it can
be moved or removed. Escape or Done closes. Reset asks first, then offers Undo while the screen stays open
(`taos-dock section undo` works later). Reset puts back the sections and the look; pinned apps are never touched.

The sections are `apps` (launcher, pinned, open and minimised apps; it can be moved, never removed, so the launcher and
the pins cannot be lost), `agents`, `cpu`, `memory`, `limits`, `disk`, `status` (Quick settings), `pill` (Live
activity), `search`, `overview`, `notifications`, `downloads` and `clock`. A measuring section is offered only where
it can be read on this computer. Inside the apps section, the Look column's "Apps shown" switches Pinned and Open.

| Old settings panel | On the Customise screen |
| --- | --- |
| Position | Look > Place |
| Floating or attached | Look > Edge |
| Size, Magnification | Look > the same sliders |
| Hide automatically, Hide while tiling | Look > Hide: Never, When tiling (the default), Always |
| Show on | Look > Screens: Main, All |
| Zone style | Look > Sections: Theme, Islands, Lines, Gaps |
| Pinned and Open zone switches | Look > Apps shown |
| System, Custom and measuring island switches | add or remove that section |

By keyboard: the first stop is the sections of the dock. Tab and Shift+Tab go through them, the arrows move the one in
focus, Delete removes it, then Tab reaches the cards, the Look rows and the buttons. Each section, minus, card and
choice has a name; moves, adds and removals are announced to a screen reader. With reduced motion nothing slides.

The order is `"sections": [...]` in `dock.json`. It holds order only; which sections are on stays in `zones` and
`hiddenMetrics`, so the zone commands keep working (moving a zone moves its sections together). A file without the key
looks as before and is not rewritten until something is changed; after the first change each section is its own
island. Names this version does not know are kept in the file. The same engine serves the command line:

```
taos-dock sections [--json]            # id, on/off, label
taos-dock section add <id> [position]
taos-dock section remove <id>
taos-dock section move <id> <position>  # 0 = first
taos-dock section reset
taos-dock section undo
taos-dock customise                    # opens the screen in the running dock
```

On a screen too narrow for every section at the smallest icon size (1024 px wide with all of them on), the ends of the
row are cut off while customising; the keyboard and the command line still reach them.

**Live readouts.** The Downloads item watches the XDG download folder (QFileSystemWatcher, debounced). The
notification badge polls `GET /api/notifications/count` on the controller every 30 s with the desktop's session file
(`$XDG_RUNTIME_DIR/taos/session`, owner-only, never a symlink); with no session the count is unknown and no badge shows.
`TAOS_DOCK_NOTIFY_COUNT=off` turns the poll off.

**Decisions number.** The Decisions icon (pinned or running) carries the number of things waiting, the same things the
Pending tab of Decisions lists: questions (a request to pair a device is one), agent access requests and scope
requests. The dock reads those lists with the desktop's session, again whenever the controller's event stream says
something changed and every 30 s, so an answer given on the web, a device or another desktop takes the number away.
The icon's accessible name says it ("Decisions, running, 1 window, 2 waiting"). With no session or no answer the number
is unknown and no badge shows. `TAOS_DOCK_NOTIFY_COUNT=off` turns this off too.

**Size and magnification.** `size` is the icon size in pixels, 20 to 64, or a word: `small` (28), `medium` (36),
`large` (48). `magnify` is how far the icon under the pointer grows, in percent, 0 (off) to 100; `true` is 55 and
`false` is 0. A word in the file stays a word: nothing is rewritten on upgrade. Everything in the dock is the 28 px
drawing scaled by size / 28 (islands, gaps, padding, badges, island text); text is never under 10 px. The open pill
card keeps its own size. A `cells` theme keeps its fixed cells.

Both are sliders on the Customise the dock screen and in Settings, and dragging the empty space between two sections away
from the screen edge (or towards it) changes the size too. The dock follows while the pointer moves; the file is
written once, on release. From a terminal or an agent:

```
taos-dock set size 24            taos-dock get size
taos-dock set magnify 30         taos-dock get magnify
taos-dock preview size 40        # shown by the running dock, not written
taos-dock preview magnify 80
taos-dock preview end            # back to the file (also happens by itself after 20 s)
```

The accessibility tree has them as sliders: `Size` and `Magnification` (`dock-settings-size`, `dock-settings-magnify`;
`setting-dock.size`, `setting-dock.magnify` in Settings) and `Dock size` on the dock itself (`dockSizeHandle`).

**Fit.** On a screen too narrow for the row, the measuring islands fold away first, in the usual order. A dock still
longer than its screen then shrinks its icons two pixels at a time until it fits (never below 20 px). The chosen
number stays in the file. Above 28 px the island card keeps room for a short title, and the icons give up size before
it is squeezed further. With the dock on several screens it is laid out for the smallest of them.
`dockshot` renders every look offscreen: `--zone-style`, `--clock`, `--notify N`, `--decisions N`, `--downloads N`,
`--pinned-from <dock.json>`, `--scene strip-menu [--sub]`.

The dock follows the desktop/tiling mode: `~/.config/taos/desktop.json` (written by the window engine) and the
focused sway workspace decide it. On a tiling workspace the dock behaves as auto-hide (no reserved space)
whatever `autohide` says, unless `hideInTiling` is false; in desktop mode `autohide` from dock.json applies.

## App icons installed while the shell runs (`shell/common/iconwatch`)

The dock (and its taskbar), the app menu and search, the overview and window switcher, the desktop icons and the
notification pop-ups show the icon of an app installed or updated while they run, without a restart. Three things
remember an icon, or that there was none, and `taos::IconWatch` clears each: Qt's icon loader (its theme folders and
their `icon-theme.cache`, dropped by setting the search paths again), the QML picture cache (every `image://` icon
URL gets `?r=N`; providers strip it with `plainId`) and a part's own cache (cleared on `changed()`). It listens for
folder changes in the icon theme folders, `pixmaps` and the application folders, never polls, and reloads nothing
unless one of those folders changed. Limit: a picture overwritten in place (not renamed into place) with no cache
renewal is not noticed. A new part that draws app icons uses the same class.

## Dock status island and Quick settings

When the floating dock is shown on an output (not in taskbar mode and not hidden by a theme), `taos-dock` publishes
the output name on the session bus (`my.taos.DockPresence`, `/my/taos/DockPresence`, `activeOutputs`). `taos-bar`
watches `DockPresenceClient` and hides its own network, sound and battery indicators on that output; if the dock
vanishes or switches to taskbar mode, a 2-second grace timer expires and `taos-bar` restores them automatically so
controls never disappear. Inside the dock's System zone, the `status` item (`StatusFace.qml`) shows network state,
volume and battery and opens the blurred `QuickSettings.qml` panel (radius 28, `glassPanel`), backed by the shared
`taosbar_core` `NmClient`, `Network`, `BluezClient`, `Audio` and `Battery` singletons.

**The first page** (`QsMain.qml`, 392 px wide):

* **Tiles**, two by two: Wi-Fi, Ethernet, Bluetooth, Sound. Pressing a tile switches it; its arrow opens the page.
  Hardware that is not there has no tile, and a tile left over at the end takes the whole row. One cable port: the tile
  switches it (turning off the only connection asks first). More than one: the tile says how many and how many are
  connected, and opens the network page, which lists each with its own switch.
* **Sliders** (`bar/qml/ThickSlider.qml`, the shared thick slider of the panels): brightness and output volume. Brightness
  shows only when the screen can do it (below). The icon sits on the fill, the number at the far end; Left and Right
  move by 5, PageUp and PageDown by 10, Home and End go to the ends.
* **Pages** (the network, Bluetooth, sound and display bodies of the bar's menus, `bar/qml/*MenuBody.qml`; see "The
  panel pages" below): the Wi-Fi and Ethernet tiles and their arrows open the network page, the Bluetooth arrow the
  Bluetooth page, the Sound arrow the sound page, the Display button the display page. Each has a back button.
* **Buttons**, four to a row, only ones that work here: Quiet (Do Not Disturb, the same `dnd` setting as Settings and
  `taos-toasts dnd`), Dark, Screenshot (only with Spectacle installed), Display.
* **Bottom line:** the person's picture and name, Settings, Lock and the power choices Sleep, Restart and Shut down
  (the last two take a second press).

Quick settings closes on Escape (from a page: back to the first page, then closed), on a click outside, and when it is
asked for a second time (the dock item again, or the same page again from the pill or a command). A dock that hides
stays shown while it is open.

While the screen is locked, or before the lock has answered (`common/lockwatch`, fails closed), the panel names no
person, network or device, the pages cannot be opened, and Screenshot, Settings and the power choices are hidden.

**Brightness** (`display/src/brightness.*`): read and written only through child processes, so nothing waits on the
screen. First the compositor's control (`kscreen-doctor -o`, then `output.<name>.brightness.<n>`; KWin, Plasma 6.3),
preferring the screen the panel is on; else the machine's backlight (`/sys/class/backlight`, set through logind's
`SetBrightness`). Never below 5 %. The same from a terminal or an agent: `taos-display brightness [percent]`. Not yet
checked on a real screen, and the idle dimming of `taos-power` still returns to 100 % afterwards, whatever was chosen
here.

Tests: `test_quicksettings` (the real `QuickSettings.qml` over fake NetworkManager, BlueZ, sound, screen and lock;
`TAOS_QS_SHOTS_DIR=<dir>` saves pictures of its states) and `test_brightness`.

## Dock agents panel

A click on the agents island (`dock/qml/AgentsPanel.qml`) shows who is there, instead of opening the Agents app; the
panel's **Open Agents** button does that. While an agent waits for your answer the island turns amber and says how many
wait; on a side dock (or when the island is folded to its icon) the number is a badge on the icon (above nine: 9+). In taskbar mode there
is no island and no panel: the command below opens the Agents app.

* **Lines:** one per agent: mark, name, state in words and, for a working agent, the kind of its last recorded step
  ("Used a tool"; no task or message text). Those waiting for an answer come first, then by name. An agent only the
  island knows (it runs outside this controller's containers) has no pause or stop, and says so.
* **Actions:** only those that fit the state: Pause and Stop (running), Resume (paused), Start (stopped or failed), then
  Message (opens Messages with that agent) and Open (the Agents app on that agent). Stop asks first. One request per
  press; the line's buttons are disabled until it is answered; a refusal is written on the line. The stop question's
  **Stop** is in the danger colour and the cursor starts on Cancel. No action is taken for
  0.4 s after the lines changed places. Restart is in the Agents app.
* **One engine:** the list, the actions and their rights are the native Agents app's (`apps/agents/src/agentdirectory.cpp`
  over `qt/taosqt`), built into `taos-dock`; who works and who waits is the island's own `GET /api/agents/working`. The
  controller decides who may do what.
* **States:** loading, not signed in, controller not reachable (with Try again), not allowed and no agents each have
  their own sentence. The island itself still hides when there is nothing to show; the command below opens the panel
  even then.
* **Privacy:** while the screen is locked (or the lock has not answered) or a full-screen window is in front, the panel
  closes, cannot be opened and reads nothing. Signed-in state and requests exist only while the panel is open.
* **Keyboard:** Super+D, the agents island, Enter. Up and Down move between agents; Left, Right and Tab through the
  controls; Enter or Space presses; Menu or Shift+F10 (or a right click) opens the line's actions; Escape cancels the
  stop question, then closes. Every control has a spoken name ("Pause Researcher").
* **Terminal and agents:** `taos-dock activate metrics:agents` opens the panel. The actions themselves:
  `taosctl agents pause|resume|start|stop <name>`, `taos-messages --agent <name>`, `taos-agents --agent <name>`.
* **Build:** `taos-dock` compiles `native/taos-client-ffi` with cargo (`TAOS_CARGO_TARGET_DIR`, `TAOS_CARGO_OFFLINE`, as
  for `native/qt`).

Tests: `test_dockagents` (the drawn dock and panel over the Agents app's fake controller; `TAOS_DOCK_AGENTS_SHOTS=<dir>`
saves pictures).

## Dock AI limits island

How much of each AI plan is left, as rings in the dock and a panel behind them (`dock/src/ailimits*` for the rules,
`dock/src/dockmetrics_limits.cpp` for the request, `dock/src/limitspanel.*` and `dock/qml/Limits*.qml` for the panel,
`dock/src/limitswarn.*` for the warning).

* **Where the numbers come from:** `GET /api/ai-limits` on the controller, asked with the desktop's own session on the
  same 15 s poll as the agents island, one request at a time, only while the dock is shown and the screen is unlocked.
* **When the island shows:** only with at least one plan that still has a valid window. Any other answer or none hides
  it at once; old numbers are not kept. The controller answers "off" until the person turns AI limits on there
  (`PUT /api/ai-limits/switch`).
* **Rings:** one per plan. One plan: the outer ring. Two: outer and inner, in the answer's order. More: the two with the
  least left, in the answer's order.
* **Load colours:** warning above 80 % used or when the plan would run out before its reset, danger above 92 % used, grey
  for an old figure (seen more than 30 minutes ago). The tip, the spoken name and the panel say the same in words.
* **Numbers or names:** Customise the dock, Look, **AI limits**: Rings, Numbers (`38 %  5 %`) or Names
  (`Claude 38 %`). Also `taos-dock set limitsStyle rings|numbers|names`. A dock on the side always draws rings.
* **Island shape:** as rings, a circle as high as the other islands in the island style; otherwise an ordinary slot.
* **Passed windows:** a window whose reset time has passed is not shown, also between two polls. When a plan's weekly
  window has passed the whole plan goes until the next answer brings the new week.
* **Panel:** a click on the island. One card per plan: ring, name, pace, what is left of its tightest window and when
  that resets, then each window with a bar. Escape, a click outside (also on the island) or `activate` again closes it.
  Up, Down and Tab move between the plans.
* **States, each in one sentence:** reading, not signed in, controller not reachable, not allowed, controller without
  the route, switched off, on but no current figure, could not be read. Try again where asking again can help.
* **Pace:** the mark on a bar is where even use would be now: a window lasts 5 hours or 7 days up to its reset, and the
  mark is the share still ahead. **Runs out about ...** is said only for the window the route names (only its figure has
  an age), when that age is at most 30 minutes, a tenth of the window had passed when it was seen (30 minutes, or
  16 h 48 min), at least 5 % is used, and the estimate falls before the reset. The same data with a later estimate says
  **Lasts at this pace**. With less, nothing is said. It is one reading carried forward, not a history: a burst followed
  by a pause reads as a steady rate.
* **Warning:** one notification when a window is above 92 % used, and one when it is back (its reset has passed, or
  the same window reads more left). One per window, also across a restart of the dock
  (`~/.local/state/taos/dock-limits.json`). It goes through `org.freedesktop.Notifications`, so Do Not Disturb applies.
  Never while locked, never from an old figure. Because the dock only asks while it is on screen, an auto-hidden dock
  warns when it next shows, and a dock in taskbar mode does not warn.
* **Privacy:** while the screen is locked (or the lock has not answered) or a full-screen window is in front, the panel
  closes, cannot be opened and `taos-dock limits` says nothing about any plan.
* **Terminal and agents:** `taos-dock activate metrics:limits` opens or closes the panel, also when the island is
  hidden. `taos-dock limits [--json]` prints the same figures, answered by the running dock (exit status 1 when nothing
  may be shown). In taskbar mode there is no island: `activate` opens Activity and `limits` says they are not being
  read.
* **Switch:** the island's switch in the dock's settings and "Hide from Dock" work as before; the dock keeps asking
  while it is switched off, so that the switch stays there to turn it on again.
* **Not sent by the controller, so not shown:** spare resets, a history, the age of each window (only of the named one),
  the window's start, and a line for models of your own.

Tests: `test_dockailimits` (fake controller on 127.0.0.1, controlled clock), `test_dockailimitsqml` (the real
`Dock.qml`), `test_dockailimitswarn` (pace, levels, states and the notifications on a private bus) and
`test_dockailimitspanel` (the drawn dock and panel; `TAOS_DOCK_LIMITS_SHOTS=<dir>` saves pictures). A picture from a
saved answer: `dockshot out.png --metrics --limits answer.json [--now <epoch seconds>]`.

## Top bar system menu (`taos-bar`, tsk-lgwuhe)

- Clicking the **taOS mark** (a rounded square) at the far left opens a left-anchored glass drop-down (`SystemMenu.qml`, `SystemMenu` singleton) with About this computer, Settings, Updates, Store, Recent items (with Clear), Force quit, Sleep, Restart, Shut down, Lock screen, and Sign out. A row whose program or service is absent is hidden; Sleep, Restart and Shut down are also hidden when logind answers `no` or `na`. `systemctl` is used only when logind cannot be reached, never after it refused or did not answer.
- The menu closes only when what was asked for worked. Otherwise it stays open and says what did not.
- **Updates** shows a dot when a newer signed version is offered. The bar runs `taos-desktop-update check` (network) at most every four hours, keeps the answer in `~/.cache/taos/bar-update-check.json`, and reads the local `taos-desktop-update status` to drop the dot once that version is installed. A check made while offline is not repeated for four hours either.
- **Force quit** lists the open windows. **Quit** asks a window to close. One still open three seconds later offers **Force quit**, which sends SIGKILL to its process after checking that it is the same process (start time), this person's, and not a piece of the desktop. A click on the name does nothing. With `taos-activity` and no `taos-window`, the row opens Activity.
- **Restart**, **Shut down** and **Sign out** ask first and wait for an answer; Escape, Cancel or closing the menu cancels. Sign out first signs the taOS account out (`taos-session logout`, when installed, waiting at most five seconds), then runs `taos-kwin-session logout`, and only if that fails KDE, `loginctl` or `swaymsg`.
- The app launcher sits beside the mark only on a screen without the floating dock (the dock has its own).
- `MenuFrame.qml` supports both left- and right-anchored menus, arrow keys, type-to-find keyboard focus, and Escape to cancel confirmation or close and return focus.
- Clicking the date and time opens the dock's home panel (`activate system:status` on `$XDG_RUNTIME_DIR/taos-shell/dock.sock`).

## Installing the whole desktop

`native/install-desktop.sh --shell-build <dir> --apps-build <dir>... [--root <fake root>]`
(run by root; idempotent) checks the KWin component statically (`native/kwin/check-static.sh`) in place of the old
compositor config validation, backs up `/opt/taos/shell/bin`, `/opt/taos/apps/bin` and `/opt/taos/kwin`, installs the
shell pieces, apps, themes and the KWin session files (`native/kwin/install.sh`), sets `TAOS_SHELL_COMPONENTS`, and
prints a rollback command. There is no compositor argument: the desktop runs on KWin. A build directory name may
contain spaces. It restarts nothing. `native/restart-desktop-pieces.sh` (as the logged-in user, inside the session)
restarts the shell components through `taos-shell-session` (the KWin session's component list, which includes the
window bridge) and asks KWin to reconfigure only with `--reload`. KWin itself is never restarted.

## Session packages other toolkits depend on

Debian trixie packages the desktop session needs besides the build dependencies:

```text
apt install chromium xdg-desktop-portal xdg-desktop-portal-gtk gsettings-desktop-schemas
```

* `chromium`: web apps (`taos-webapp`).
* `xdg-desktop-portal` and `xdg-desktop-portal-gtk`: publish the colour scheme (`org.gnome.desktop.interface
  color-scheme`) to running Chromium and GTK apps, so dark and light follow taOS live. Without them a running
  Chromium reads the setting once at start; the web apps engine then adds `--force-dark-mode` to a dark launch.
* `gsettings-desktop-schemas` (and the `gsettings` tool from `libglib2.0-bin`): what `taos-window-session-hook`
  writes to. The hook publishes the taOS appearance (dark, light, auto resolved now) as `color-scheme`
  (`prefer-dark` or `prefer-light`) and `gtk-theme` (`Adwaita-dark` or `Adwaita`) at session start and on every
  change of `appearance.json`; it does nothing when `gsettings` is missing. It is started by the sway snippet
  (`exec taos-window-session-hook watch`) and by `restart-desktop-pieces.sh`.
