# native/kwin: the taOS desktop session on KWin

The files of the KWin session that were hand-placed under `/opt/taos/kwin` on the first desktop
machine, brought into the repository as they run there (no behaviour change). KWin itself is the
distribution's own `kwin-wayland` package (GPL-2.0-or-later, a dependency, never bundled or patched).

| Directory | What it is |
|---|---|
| `session/` | `taos-kwin-session` (starts KWin, then the shell), its inner program, the defaults seeder, the display apply script, the monitor wake script, the remote-attach display check (`taos-display-attached`), the login entry. `taos-screenshot` wakes sleeping monitors before a Spectacle capture and afterwards puts back to sleep only those that slept. Region captures (`--no-limit`) wait for a person to draw: they have no time limit and the monitors stay on, also when an older full-screen capture ends meanwhile. Full-screen captures wait for each other. A display held by a remote attach is left untouched |
| `bridge/` | the window bridge (`taos-kwin-bridge` daemon, `bridge.js` KWin script), the window rule (`window-fit.js`, see below), the tiling rule (`window-tiles.js`), the edge rule (`window-edges.js`) and the `swaymsg` stand-in for old callers. The keys live in `bridge.js`: the table maps a key to a fixed taOS command (Meta+Space the launcher, Meta+Return the terminal, Meta+D the dock's keyboard, Meta+Shift+N the notifications' keyboard, Meta+F10 the first menu of the current app in the top bar, Meta+L the lock, Meta+Shift+E the sign out); the daemon maps the command to its argv, so nothing from the script is ever run as text. The screenshot verbs refuse a locked session with a clear "screen is locked" answer instead of calling Spectacle, which hangs on KWin's refused capture request. Every listed window carries `location`, the place it runs, which `taos_window_location.py` reads from the window's process under `/proc` (an app group's window arrives through the runtime's socket proxy): "host", "app-group:<name>", "container:<name>", or "" when unknown (never "host"). Cached per pid and start time |
| `profiles/desktop/` | KWin defaults (seeded into the person's config, missing keys only), the key table, the shell component list |
| `decoration/` | the taOS title bar (plain QML for KWin's Aurorae loader) |
| `lock/` | the taOS lock screen, in the path kscreenlocker reads (it borrows a Plasma shell package name), plus its Qt Quick Test (`lock/tests/`, registered as the `lockscreen-unlock-order` ctest) that pins the Plasma 6 unlock order |
| `grants/` | what KWin needs to find installed apps and their permissions: the minimal application menu, the Spectacle definitions and defaults, and `distribution-deps.list`: the programs the distribution provides that a grant may Exec while the bundle does not ship them (Spectacle, installed by the session package and the netinst first boot). `check-static.sh` accepts a grant whose program is in that list even when the install root does not have it; anything neither shipped nor declared still fails |
| `power/` | `taos-power`: display sleep, lock and sleep. The idle service (a supervised shell component), the `taos-power get\|set\|plan\|status\|lock\|picture` command line and the inhibit service for playing video. See below |
| `wallpaper/` | `taos-kwin-wallpaper`: per-monitor swaybg launcher on the "desktop" layer (always prepends `-o '*'` fallback for hotplugged monitors), watches `appearance.json` with inotify and reloads on SIGHUP (including `workspace.screensChanged` forwarded by `taos-kwin-bridge`), keeps the last surely-visible swaybg for 1.5 s overlap so reloads do not flash and keeps the previous wallpaper on reload failure, checks `auto` mode's `nextChange` in-process without polling, and maintains `$XDG_STATE_HOME/taos/current-wallpaper-lock` while the person chose a lock screen picture of their own (moved at once, with or without a redraw), and `$XDG_STATE_HOME/taos/current-wallpaper` pointing to the dark variant of the same picture (with or without the taOS name, as on the desktop) for the lock screens (which also apply a dark contrast scrim over bright theme-own pictures). It runs as the child of `taos-piece-host` (`native/shell/piecehost/`), so that the updaters already installed see it; the pid in `wallpaper.pid` is the script's own |
| `swaybg/` | recipe, patch and licence of the wallpaper layer binary. The binary is never committed: `swaybg/build.sh` builds it |
| `manifest/` | `host-listing.tsv`: the read-only listing (mode, sha256, link targets) of the hand-placed tree; `deliberate-differences.tsv`: every way the repo install differs, with the reason |
| `layout.tsv`, `install.sh`, `check-static.sh` | repo path to install path; `install.sh --destdir DIR` installs into `DIR/opt/taos/kwin`; `check-static.sh` is the check `native/install-desktop.sh` runs before installing |
| `tests/` | the manifest test, the grants test, the hygiene test |

## Phone session (`--profile mobile`)

`taos-kwin-session --profile mobile` is the phone's session. It starts locked, opens every app maximised with no title
bar, and keeps the launcher on screen under the apps as the home screen (`taos-launcher daemon --home`). The bar's taOS
button runs `taos-home`: `taos-window home` puts the open apps away (they keep running), then the launcher goes back to
its start. A swipe up from the bottom edge opens KWin's overview; when the last app in it is closed, `taos-kwin-bridge`
closes it and shows the home page (`tests/test_last_window.py`). Its KDE defaults
(`profiles/mobile/`) are read through `XDG_CONFIG_DIRS` and never copied into `~/.config`, because Plasma Mobile uses
the same account. `taos-screen-guard.service` owns screen off. Any end nobody asked for exits with a failure, so the
unit that runs it can bring the previous shell back. Only TERM (`systemctl stop`) asks for an end: a hangup of the
terminal or an interrupt is a failure too.

Both sessions first give up any right the login handed them (systemd's gives `CAP_WAKE_ALARM`): bubblewrap refuses to run
with one, and then no Flatpak app starts.

At its start the phone session sets the internal panel upright and turns off its automatic rotation (`kscreen-doctor`);
the desktop session does not touch rotation. `tests/window-fit/test_home_rotation_kwin.py` turns the display in a real KWin
and checks that the home screen and the bar keep the right size. `tests/window-fit/test_phone_shade_kwin.py` pulls the
bar's panel down with a finger and checks that the windows below stay where they are.

The session looks every 20 s and ends itself when the panel could stay lit unattended:

- the guard is not running, or has restarted more than three times within an hour;
- three looks in a row: the guard's health file (`$XDG_RUNTIME_DIR/taos-screen-guard.health`, written by taOSmobile's
  guard) is missing, stands still, or says anything but `ok`;
- three looks in a row: KWin does not answer a call to the lock, which its own event loop has to answer.

KWin is then killed if it does not quit by itself, also when a stop was asked for: the login moves the session out of the
unit's cgroup, so systemd cannot be relied on for that. A guard that writes no health file ends the session after a minute. The
watcher only ever ends its own KWin: once that is gone it leaves and stops nothing, because a newer session may be running.

## Title bar: move, resize and frame styles (`decoration/`)

The taOS Aurorae decoration (`decoration/taos/contents/ui/`) supports two styles configured in `auroraerc` under `[taos]` and reloaded live on KWin reconfigure (no logout or KWin restart):

- **`islands` (default):** 48 px top border (40 px floating glass islands with 8 px gap; 4 px gaps when maximised), 0 px sides/bottom. Island 1 holds close, minimise and full-size buttons (`32x28` cells, glyphs always visible, close turns danger on hover, unsupported buttons hidden on dialogs); Island 2 holds the app icon and elided title. Optional `hideInactive=true` fades both islands out in 160 ms on inactive windows (0 ms when animations are off), clears the blur mask, keeps the 48 px strip reserved, and brings the islands back on hover. The shadow is drawn around the window body only, not around the empty strip between and beside the islands.
- **`glass`:** 44 px top border, 8 px sides and bottom (0 px sides/bottom and radius 0 when maximised), one glass pane (`radius: 24`), 15 px ring buttons on the left (glyphs on group hover) and centred icon and title.

Real blur behind the glass is supplied to KWin via `supportsMask: true` and `decorationMask` (`QRegion`) from the optional C++ QML module `org.taos.kwin.glassregion` (`decoration/glassregion/`, built in CI, shipped in the native bundle under `/opt/taos/shell/kwin-qml` and added to `QML_IMPORT_PATH` by `taos-kwin-session`). `main.qml` loads it through a `Loader` (`GlassRegionBridge.qml`), so the decoration still loads cleanly without blur if the compiled plugin is absent. The mask is given in item coordinates, shadow padding included: KWin's Aurorae takes the padding off itself (`updateBlur`), so taking it off here as well would put the blur 26 px left of and 18 px above the glass.

The same module hands the frame the accent colour of the chosen theme and palette (`accent`, from `appearance.json` and the theme files, with the theme parser of the shell). `main.qml` draws it as a 2 px line just outside every window: full strength on the window in use, 55 % on the others, nothing on a maximised one. On a tiled window the sides at the edge of the screen or at a panel have nothing visible beyond them, so with the glass frame the line lies on the frame there (the islands frame has no border of its own at the sides and keeps the line outside). One `AccentSource` serves all windows, reads again when a file changes, and in automatic mode looks at the clock once a minute. An accent with less than 3:1 against the frame gives way to the colour of the text. Without the compiled module the line has the ink of the frame.

Windows that draw their own title bar get the same line from `effect/accentborder/`, a KWin effect (`taos_accent_border`, switched on in the desktop `kwinrc`). It takes the colour from the same `AccentSource`, has no line on a maximised, tiled-to-all-sides or full-screen window, and none while another effect scales or moves the window. On the sides that lie at the edge of the screen or at a panel the line is drawn on the window instead of outside it. KWin does not tell how a program rounds its corners: a corner whose pixel is solid, or that lies in a corner of the screen, is square, any other has 12 px, each corner on its own. The colour is converted to what the picture of that screen uses, because KWin dims a screen without its own backlight in the picture itself. The effect is built against Debian's `kwin-dev`, lies in `/opt/taos/shell/kwin-effects` and fits only the KWin version it was built for; KWin leaves out any other and starts without it.

The title shows the app's icon through `AppIcon.qml` (`Kirigami.Icon`). Most app icons are SVG files, which Qt only draws with `qt6-svg-plugins` (a dependency of the session package). `IconCheck` of the same C++ module looks at the icon's pixels: an icon that draws nothing gives way to the first letter of the title.

A drag anywhere on the taOS title bar (including the transparent strip between islands) moves the window. Only the top 3 px of the bar resize it from the top (with the corners there). The sides, the bottom and the corners are also grabbed just outside the window (7 px). Aurorae passes no grab area above a window on to KWin, so the top strip is inside the bar.

## Edge rule: a resized edge stops at the gap (`bridge/window-edges.js`)

Dragging an edge towards the dock (or the bar) stops at the edge of the usable area, so the same gap stays as beside
new, maximised and tiled windows. The area is KWin's own maximise area; no second gap number exists. KWin snaps to it
within a few pixels while you drag; further than that the window follows the pointer and is brought back when you let
go. An edge that was already past the area when the drag began (a window moved behind the dock) is left alone, and
moving windows is unaffected. An edge with no dock or bar beyond it is free. `taos-dock` names its surface `dock` on
KWin, because KWin otherwise treats it as a window and snaps edges onto the dock itself. Limit: cancelling a resize
with Escape after dragging past the gap leaves the window ending at the gap. Desktop session only.

## Tiling rule: stacked windows get equal heights (`bridge/window-tiles.js`)

KWin's quick tiling (drag to an edge or corner, Super+arrows) keeps one top/bottom split per screen: a split dragged
once stayed for later windows while any tile was occupied, and its halves are halves of the screen, not of the space
between the bar and the dock. Each time a window enters or leaves a top or bottom tile the rule sets that split back to
equal halves of the usable area, moved only as far as a window's minimum height needs (if the two minimums cannot both
fit, halves). A split you drag stays while the same windows are tiled. Quick tiling stacks two, never three. Custom
tile layouts (Meta+T) and left/right splits are untouched. Desktop session only; no settings.

## Window rule: a new window fits the usable area (`bridge/window-fit.js`)

A new window never opens behind the dock or under the bar. If it is larger than the usable area of its screen, or
partly outside it, it is shrunk to fit and moved inside. A window that already fits is not touched. KWin only tells a
window how much room there is (`xdg_toplevel.configure_bounds`); Chromium and Electron do not read that, which is why
the desktop enforces it, for every app, with nothing set per app.

- **Area:** KWin's own area for a maximised window on that window's screen (`clientArea(MaximizeArea, window)`), so
  the reserved space of the dock and bar, several monitors and scaling are KWin's business. A dock set to hide
  itself reserves nothing, and new windows may then use the full height.
- **When:** from the moment a window appears until it has settled, followed through the window's own signals (no
  timer, no polling). It has settled when you start to move or resize it, when it goes full screen, maximised or tiled,
  when the rule's own change has taken effect, when its geometry next changes and fits, or when you switch away from
  it. After that it is yours: move it anywhere (resizing stops at the
  gap, see the edge rule below). So a window that already fits and has done none of these, and then grows
  past the area by itself, is fitted once.
- **Never touched:** full screen, maximised and tiled windows, dialogs no larger than the area, popups and menus,
  panels, the dock, the desktop, notifications, the lock screen, the on-screen keyboard, X11 override-redirect windows
  and a window being dragged. Windows already open when the script loads are left as they are.
- **Minimum size:** an app's minimum size is respected; if it cannot fit, it starts at the top left of the area so its
  title bar can be reached. An app that ignores the size it is given is asked once, and its title bar is kept in reach.
- **Phone:** not loaded by the phone session (`TAOS_KWIN_PROFILE=mobile`), where every window is maximised.
- **Restarting the bridge** (after a crash, or `restart-desktop-pieces.sh`) unloads both of its scripts, loads the
  window list first and then the rule, starts them with `org.kde.kwin.Scripting.start`, and waits for `bridge.js` to
  report; if it does not, it loads again and logs an error. `/Scripting/Script<n>` is never used: KWin numbers a
  script by how many are loaded, so that path can belong to another script. A rule that is missing or broken does not
  stop the window list or the taOS keys.
- **Install or remove on a running desktop** (no sign-out), from a checkout, in the desktop user's own session:
  `sudo native/kwin/install-window-fit.sh`, and `sudo native/kwin/install-window-fit.sh back` to undo. It changes
  `bin/taos-kwin-bridge` and `share/kwin-scripts/window-fit.js` (keeping the old bridge beside it), adds
  `lib/taos_window_location.py` (`back` removes it again) and has the session's supervisor restart the bridge.
  Windows already open are not changed.

## Display sleep, lock and sleep (`power/`)

`taos-power daemon` is a shell component (see `profiles/desktop/shell.env`), so the session supervisor restarts it
if it dies. It replaces the hand-placed `taos-display-sleep-stopgap` user service (a `swayidle` command line that
nothing in the repo started; `taos-kwin-session` now only stops that old unit at session start so the two cannot race).

- **Settings** live in `~/.config/taos/power.json` (`$TAOS_POWER_CONFIG` overrides). Settings > Lock and screen writes it;
  an agent or a script does the same with `taos-power set <key> <value>` (no terminal step is ever needed from a person).
  The service watches the folder and re-reads the file within a moment: no logout, no restart.

  | key | meaning | default |
  |---|---|---|
  | `display_off` | minutes without input before the display turns off; `0` or `never` | 10 (never with a screensaver) |
  | `saver_start` | minutes without input before the screensaver starts; `0` or `never` is no screensaver | 0 |
  | `require_password` | minutes after the screensaver starts or the display turns off, whichever is first, before a password is needed; `0` immediately, `-1` or `never` | 0 (5 with a screensaver) |
  | `sleep_ac`, `sleep_battery` | minutes before the computer suspends (mains, battery); `never` | never |
  | `keep_on_media` | a playing video keeps everything on until the screen is locked; any other program that asks (a chat app, music, a call, a download) only holds back sleep | true |
  | `dim_before_off` | dim the screen 30 s before it turns off (needs a display timeout of 2 minutes or more) | true |

  `taos-power plan` prints the timers these settings make; `taos-power status` shows the service, its inhibits and which
  screensaver names it owns. A setting of never creates no timer at all.
- **Lock time**: the earlier of `saver_start` and `display_off` (leaving out one that is off), plus
  `require_password`. So the PC still locks when the display is set never to turn off. A sleep from this service's
  own timer locks first unless `require_password` is never. The picture program is not part of the tree
  yet (see **The picture** below), so so far `saver_start` only moves the lock and the two defaults. It is set in
  Settings, Lock and screen, or with `taos-power set saver_start 10` (`never` to undo).
  - The screensaver defaults (password after 5 minutes, display never off) stand in only for keys that are not in the file and are never written, so
    turning it off brings the earlier plan back. A key in the file counts as the person's choice.
  - A `saver_start` that cannot be understood counts as 10 minutes with the password at once, so it still locks.
    A file without `saver_start` behaves exactly as before. A whole number written as 10.0 is read as 10.
  - A service from before this rule runs on after an update until the next sign-in and ignores `saver_start`. The
    service writes which rule it knows (`"rules": 2`), its process start time and its connection state to
    `$XDG_RUNTIME_DIR/taos-power/state.json`. A screensaver lock is promised only for a live process whose start time
    matches, that knows the rule and is `running`. Otherwise `plan` shows the settings without the screensaver, and
    `status` and Settings say why: not connected to the compositor, or a sign-out and sign-in is needed.
- **The lock time holds** once the `saver_start` time has passed. The service keeps that moment and the lock time on
  `CLOCK_BOOTTIME` (sleep counts) in `$XDG_RUNTIME_DIR/taos-power/lock-due.json` (mode 0600) and locks by its own
  timer. While the open picture is up, input does not clear it but moves it (see **The picture**). Otherwise only
  input clears it, and only before it is due (KWin reports the same for a program of this user that calls
  `org.freedesktop.ScreenSaver.SimulateUserActivity`, so such a program can clear it too). An inhibit, mains or battery, a reconnect to KWin, or a
  restart of the service never moves it later; a time already past locks at once; a file that is broken, not a private
  file of this user, or unreadable means the lock is due (a file from an earlier boot is ignored). A changed setting
  moves it earlier at once and later only after the next input. Input is seen through one extra 250 ms timer that is
  never armed again. KWin reports no input at all while a window holds a Wayland idle inhibitor, so then the kept lock
  still comes.
- **A lock that was asked for is seen**: the service asks `loginctl lock-session` and KWin's `Lock`, and takes only
  KWin's own lock state (`org.kde.screensaver` `GetActive` and `ActiveChanged`) as proof. logind's `LockedHint` is not
  used: which session it is read from depends on the machine. Not locked: asked again every 5 seconds, and
  `taos-power status` says so.
- **Sleep from a menu or a closed lid** is locked by KWin itself: the service writes `LockOnResume` in
  `kscreenlockerrc` (true, or false when the password is never) and has KWin read it again. KWin holds the sleep delay
  itself, so this also works while the service is being restarted.
- **The picture** (`saver.py`, `show.py`): the program is `/opt/taos/shell/bin/taos-saver-host` and nothing else (never
  `PATH`, the home folder or a variable). Not installed: no show, the same lock time, and `status` says
  `no picture program installed`. `taos-power picture FILE.png` saves what it shows now, also while locked (never the
  desktop or the lock screen; the file is readable by that account only; code 1 when no picture is up). It is started as `--open` (not locked) or `--locked`, never switched.
  - `--open` at `saver_start`: only when not locked, no inhibit, no remote display (`taos-display-attached`) and no
    full-screen window (`taos-window list --json`; if that cannot be read, no show). None of these delays the lock.
  - At the lock: the lock is asked for, the open picture is ended once KWin says locked, and `--locked` starts once
    the lock screen is **drawn**. A KWin script reports that (a window with KWin's own process id covering an output,
    which is how the greeter's windows look) by calling `org.taos.Power.LockScreenShown`; a later such window (new
    monitor, restarted lock screen program) makes the picture again. KWin's "locked" comes about half a second
    before the drawing, and a picture started then ends up underneath.
  - **Locked:** any input ends it (SIGTERM, `kill -9` after 0.4 s). Locked and quiet for one minute: it returns.
  - **Open:** input does not end it. The program decides: a pointer move shows its close button, and a key, a click,
    a touch or that button makes it exit with code 0. While it stays up after input, the lock is moved to the
    password time (lock time minus `saver_start`) after the **last** input, saved in the same file. A lock that is
    due or asked for is not taken back, and with password never nothing is kept.
  - Exit code 0 is believed only if input was seen at most 2 s before it, or is seen within 1 s after: then no lock,
    and the next picture comes `saver_start` after the last input. Any other end (another code, a signal, 3 s of
    silence, code 0 without input) asks for the lock at once.
  - How input that goes on is told from a keep-awake: each second a 1 ms timer is armed, which goes idle in the first
    gap and is resumed by the next input. Input within 1.5 s: the picture stays. Otherwise, if the 300 ms probe
    timer did not fire either, a Wayland idle inhibitor is held and the picture ends; the kept lock stays.
  - Either view: an inhibit over D-Bus ends it, and so does a keep-awake. It ends before this service turns the
    display off or suspends (where the same stage also locks, it stays until the lock is seen, so that the desktop
    does not show: the stage waits 1 s between lock and the next command, KWin says locked after about 0.7 s, and
    nothing enforces that order), when the lock is seen, and when the service ends; it dies with the service
    (`PR_SET_PDEATHSIG`). A process that does not die on `kill -9` is logged and not waited for.

  **What a picture program must do** (`/opt/taos/shell/bin/taos-saver-host`):

  | | `--open` | `--locked` |
  |---|---|---|
  | lock screen permission | never asks for it | asks for it |
  | keyboard, pointer, touch | takes them (exclusive keyboard, full input region) | takes none (keyboard interactivity `none`, empty input region), so keys reach the password field |
  | pointer motion | stays, shows its close button | n/a |
  | key, click, touch, close button | exits with code 0 | n/a |
  | SIGTERM | exits | exits |

  Both views write a line to stdout in every second in which they drew, the first within 3 s of starting; 3 s of
  silence and the program is killed. Exit codes: `0` in the open view only, and only for what the person did; any
  other end is a failure. A failed open picture locks at once (unless the password is never). A failed locked one is
  started again at most 3 times in 10 minutes, then left alone until the next unlock.
  It gets `--open` or `--locked` and the session's display and folder variables, nothing else. KWin grants the
  lock screen permission to the program's path, so **the program itself must not ask for it when `--open`**. The
  package 1 probe stands in for it in the nested test (`--open`, `--locked`).
- **What KWin 6.3.6 does with idle timers** (measured, `tests/saver-lock/idle_facts.py`): a timer counts from the
  moment it is armed, not from the last input; only `ext-idle-notify` version 1 is offered, so no timer ignores
  inhibitors; input while an inhibitor is held is not reported, and the end of an inhibitor reports nothing;
  `SimulateUserActivity` counts as input. From its
  source: the timers use the monotonic clock, which stands still during sleep.
- **Changes**: the timers are armed again whenever their times or actions change, counted from that moment.
  `taos-power set` and Settings hold an flock on `power.json.lock` around read, change and write. A file that cannot be
  read is replaced (`set` keeps it as `power.json.bad`) with `require_password` 0 beside the key being set.
- **Engine**: a small Wayland client for `ext-idle-notify-v1` (no `swayidle`; KWin counts a Wayland idle inhibitor as
  activity, so a notification made here already honours it). Lock is `loginctl lock-session` (the taOS lock screen),
  display off and on is `kscreen-doctor --dpms`, dimming is `kscreen-doctor output.<name>.brightness.<n>`, sleep is `systemctl suspend`.
  Before this service suspends the computer it locks it, unless `require_password` is never.
- **Inhibit**: a browser or player asks `org.freedesktop.ScreenSaver.Inhibit` (also `org.freedesktop.PowerManagement.Inhibit`
  and KDE's `PolicyAgent.AddInhibition`) and gets a cookie. While any cookie is held all timers are removed; the last
  `UnInhibit`, or the holder leaving the bus, puts them back. Site apps (`taos-webapp launch`) run the host's Chromium
  on the host session bus, so a playing video reaches this service. The names are requested without replacing an owner.
  kscreenlocker (built into KWin) also answers `org.freedesktop.ScreenSaver` when it is running; per its source
  (`interface.cpp`, Plasma 6.3) it forwards each Inhibit to `PolicyAgent.AddInhibition` on the session bus with a blocking
  call, so this service owns that PolicyAgent name too and answers before it does any work (the timers change on the next
  main loop turn, and display commands run on a worker thread). Which of these names this service really got is shown by
  `taos-power status`. Not checked on a running KWin session yet.
- **kscreenlocker's own autolock** (default on, after 5 minutes) would lock regardless of these settings, so
  `profiles/desktop/kscreenlockerrc` seeds `Autolock=false` and `LockOnResume=true` (missing keys only: a person's own
  `~/.config/kscreenlockerrc` wins for `Autolock`; `LockOnResume` follows the password setting, see above).
- **Dimming** uses `kscreen-doctor output.<name>.brightness.<n>` (Plasma 6.3 or newer) and always restores to 100; the
  outputs it dimmed are written to `$XDG_RUNTIME_DIR/taos-power/dimmed.json` and undone at the next start if the service
  died while dimmed. Not checked on real screens yet, and the Settings row says so.
- **Not covered**: an app inside an app group container (not a site app) talks to that container's own session bus
  (`appgroups.cpp` starts one per group), so its inhibit does not reach this service until that bus is bridged.

## Window ids and pictures for the dock

`taos-window list --json` also gives each window's `uuid` (KWin's own id, what `org.kde.KWin.ScreenShot2` is asked
by) and `no_capture` (KWin's `excludeFromCapture`, false on versions without it). The dock's window previews ask
`ScreenShot2` for pictures, which KWin allows only to a program named by a grant file:
`grants/my.taos.dock.desktop`, for `/opt/taos/shell/bin/taos-dock`, installed to `share/applications/`.

The person allowed this with four limits. KWin can express none of them: `ScreenShot2` is one interface, which also
pictures whole screens, and the grant holds for as long as the program runs. The dock keeps them itself:

| Limit | Kept by | Test |
| --- | --- | --- |
| only while the preview panel is open | no request without an open panel, late answers dropped | `test_dockpreviews`, `test_grants.sh` (only `CaptureWindow`, from one file) |
| in memory only | pixels come down a pipe into a store that is emptied on close | `test_dockpreviewslimits` |
| never while the screen is locked | a lock counts from `AboutToLock`, an unknown state counts as locked | `test_dockpreviews`, `test_dockpreviewslimits` |
| never a window that forbids it | the bridge's `no_capture`, also checked when the picture arrives | `test_dockpreviews`, `test_dockpreviewslimits` |

**KWin 6.3.6 (Debian 13) has no way for a window to forbid capture**: its source has no `excludeFromCapture` or
anything like it, so `no_capture` is always false there and the last limit has nothing to act on until KWin gains one.
A window KWin cannot picture (it closed, or KWin cancels) keeps its icon or its last picture; a refusal of the dock
itself stops the asking until the panel is opened again.

Tried by hand on a real KWin 6.3.6 in a virtual machine (software OpenGL):

- The grant is honoured for the dock, also where `/opt/taos/shell` is the updater's link into `versions/` (KWin
  follows links on both sides). Refused: a plain script, a copy of the program elsewhere, and the program left in an
  older version folder. Without the grant file the dock is refused once for each opening and shows icons.
- The grant covers the whole interface: a process that is the dock may also call `CaptureScreen`, `CaptureArea`,
  `CaptureWorkspace`, `CaptureActiveScreen` and `CaptureActiveWindow`.
- It is no boundary against the person's own programs. KWin also reads grant files in a person's own data folder, so
  any program of theirs can write one for itself (tried: it was then answered), and one that can load code into
  `taos-dock` gets what the dock is allowed.
- Pictures are released when the panel closes, not overwritten: parts can stay in the dock's freed memory.

The dock asks only while it has not yet heard of a lock: a request sent in the milliseconds before `AboutToLock`
reaches it is answered, and the answer is thrown away.

## Screensaver program (`grants/my.taos.saver.desktop`)

The screensaver's picture is drawn by `taos-saver-host` (source in `native/scene/`), installed by
`native/install-desktop.sh` into `/opt/taos/shell/bin`: an update brings
that folder and its Qt as one version, while `/opt/taos/kwin` comes from the session package, which has no compiled
program. The grant file lets that one program ask KWin to show its window
above the lock screen (`kde_lockscreen_overlay_v1`). The grant is root-owned, but KWin also reads grant files in a
person's own data folder, so it does not keep other programs of the same person from being granted the same.
Only `taos-power` is meant to start the program; installing it starts nothing.

## Window management for the top bar (`grants/my.taos.bar.desktop`)
The grant gives `/opt/taos/shell/bin/taos-bar` the KWin interface `org_kde_plasma_window_management`, for the
**Window** menu of the top bar (`native/shell/README.md`). KWin follows the link in `Exec` and compares the running
program's real path, so a copy elsewhere, a script or another program gets nothing
(`tests/bar-menus/test_window_menu_kwin.py` checks a copy). Apart from Spectacle, which carries the same interface
in its own grant, no other program of taOS has it.

What the right covers, and what the bar does with it: the interface can list every window with its title and act
on any of them; the bar asks for one window at a time, the focused one, by the id the window bridge gives, keeps no
titles, and acts only on a row the person or an agent pressed, never while the screen is locked. As with every
KWin grant, a person's own programs could write a grant file in their data folder; the right protects against
programs that do not.

The bar and this file arrive through different packages (see the screensaver below). A bar without the grant, or
under another compositor, shows no Window menu of its own; nothing else changes. To take the right back, remove
the file and sign in again.

## Phone lock screen (`lock/mobile/`)

`lock/mobile/org.taos.mobileshell/` is the taOS lock screen for phones: clock, tabs and a PIN keypad, drawn in plain
QtQuick. `kscreenlocker` takes its lock screen from a Plasma shell package, so this is a shell package that carries only
the lock screen; every other shell file falls back to `org.kde.plasma.mobileshell`.

- **Turning it on:** `install.sh` installs the package and `share/profiles/mobile/plasmashellrc`, which names it under
  `[Shell] ShellPackage`. The desktop session never seeds that file; the phone session has to apply it. To go back, remove
  that key from the session's `plasmashellrc`.
- **Unlocking:** only the greeter's authenticator (PAM) reporting success unlocks. The PIN is passed to it and cleared
  from the keypad after every attempt; nothing typed is sent over the network. A success from a PAM stack that never asked
  for anything (an account with a blank password) does not unlock: the keypad says "No PIN is set."
- **Widgets:** weather, agents, alerts, stats and the torch are asked of the controller at `127.0.0.1:6969`. From its source the real
  greeter refuses `http` requests, so on a phone those widgets stay hidden for now; a local data source is planned. The
  clock, keypad and unlock do not depend on them.
- **The PIN is checked by itself** once it is as long as the last right one. Only that number of digits is kept
  (`~/.local/state/taos/lock/pin.conf`, readable by the person alone), never the PIN. There is no button then; it is back
  when the digits stand for 3 s, and after two refusals of this kind, for a PIN that got longer or shorter.
- **After a wrong PIN** the next attempt starts when PAM's own delay is over (3 s when it names none); digits can be typed
  meanwhile, Unlock waits. PAM is not asked before the keypad is open.
- **Typed digits** are dropped and the keypad closes after 15 s without a key, and at once when KWin is asked to lock
  again: before sleep (with `LockOnResume=true`) and when whatever turns the panel off calls
  `org.freedesktop.ScreenSaver.Lock` first.
- **Focus:** a plain item holds the focus so the on-screen keyboard does not open over the lock. Focus changes are logged
  as `taos-lock-focus:` in the greeter's journal.
- **Tests:** `tests/lock-mobile/run-lock-tests.sh` (needs `qmltestrunner` and `python3`; not part of `ctest`).
  `LOCK_SKELETON=1` and `LOCK_MUTATE=<name>` are runs that must fail. Exit 3 means the stub controller did not start.

## Display attach

While a remote attach (Pocket Commander, later taos-stream/taos-cast) holds a KWin virtual output that replaces a physical output, the holder writes $XDG_RUNTIME_DIR/taos/display-attached: one JSON object with the holder pid, the virtual output name and the physical output it replaces, removed on exit. Until the outputs engine has its own attached state, `session/taos-display-attached` reports whether that file exists, parses and names a live pid (exit 0 when attached, exit 1 otherwise; with -v it prints the replaced output, no side effects), and `session/taos-display-wake` skips powering the outputs off and on and logs one line to the journal when attached. A file whose pid is not alive, or whose JSON is unreadable, means not attached: a crashed holder never blocks sleep or wake. The host sleep stopgap and the outputs engine adopt the same file once the engine carries attached state (see native/specs/unified-kwin-platform-20261206.md).

The session names the folders of Flathub apps in `XDG_DATA_DIRS` (the person's own, then the machine's), so their icons
and launcher entries are found, also those of the first app installed while the session runs. D-Bus and systemd get the
same list: the service that opens a link for a sandboxed app looks for the browser there.

## Tests

    native/kwin/tests/check-manifest.sh     install into an empty root; must equal the host listing minus the written differences
    native/kwin/tests/test_layout_tools.sh  every tool taos-display-wake and taos_power look for beside themselves has a layout.tsv row
    native/kwin/tests/test_grants.sh        no restricted KWin interface is granted to an interpreter, shell or relative path
    native/kwin/tests/test_repo_hygiene.sh  no compiled binary, backup, home path, address or private name in the tree
    tests/session/test_taos_power.py        (python3 -m pytest) the power service: mapping, re-read, inhibit, never
    tests/session/test_taos_power_saver.py  (python3 -m pytest) the screensaver timing rule; old files keep their plan
    tests/session/test_taos_power_repairs.py  (python3 -m pytest) settings changes, two writers, an old service
    tests/session/test_taos_power_beams.py  (python3 -m pytest) which orbs the screensaver shows: words, defaults, bad values
    native/kwin/tests/test_last_window.py   when the phone's list of open apps closes, on a private bus with a stand-in for KWin
    native/kwin/tests/window-fit/test_last_window_kwin.py   the same in a real KWin (needs OpenGL)
    native/kwin/tests/test_wallpaper.sh     the wallpaper starts with no monitor (kscreen-doctor then never answers)
    native/kwin/tests/test_static_check.sh  the static check the desktop installer runs (native/kwin/check-static.sh)
    native/kwin/tests/test_mobile_session.sh the phone session end to end with stub programs: locked start, no guard no session, exit codes
    tests/test_distro_kwin_bridge_location.py   (python3 -m pytest) the place every window runs, over a made-up /proc
    tests/test_distro_kwin_bridge_home.py   (python3 -m pytest) the home button: which windows it puts away
    native/kwin/tests/test_session_close.sh verifies taos-kwin-session asks open windows to close before tearing down the session

    node native/kwin/tests/test_window_fit.js   the window rule against a stub of KWin's script API
    native/kwin/tests/window-fit/test_window_fit_kwin.py   the same rule in a real KWin 6 on virtual outputs, with
                                             Chromium when installed (skipped without kwin_wayland; CI requires it)
    native/kwin/tests/window-fit/test_window_feel_kwin.py  the title bar under a real pointer in that KWin: which rows
                                             move and which resize, the buttons and stacked tiles (needs the Aurorae plugin)

Not here yet (spec tasks T1 and T5): the session smoke test.

## Not imported on purpose

Editing backups (`*.bak-*`) and Python caches from the first host: left out of the listing when it was
taken. Two files that ARE in the listing are not installed, and `manifest/deliberate-differences.tsv`
says why: `bin/taos-session-select` (it chose between sway and KWin; the login now starts
`taos-kwin-session` directly) and the compiled `bin/taos-kwin-swaybg` (built by `swaybg/build.sh`).
`swaybg/build.sh` has been checked as far as the pinned download and the patch, not built end to end
(no meson on the machine this was written on).

`tests/bar-menus/test_window_menu_kwin.py` runs the Window menu in a real KWin with the shipped grant.
`tests/bar-menus/` runs the top bar's menus with a real Qt Widgets program in a real KWin (CI job `kwin-window-fit`):
the program registers its menu, the bar pairs it with the right window, a row runs, the keyboard returns, a second
window has its own menu, and with no bar (or other programs' menus off) the menu stays in the window.
