# Proof: a window above the real lock screen

Screensaver design, work package 1 (tests 3 to 6). A test only: nothing here is installed or shipped.

A small program (`probe.c`) puts a full-screen layer surface with one moving dot on the overlay layer and asks KWin's
`kde_lockscreen_overlay_v1` to show it while the session is locked. The test runs a real KWin with the taOS lock
screen inside a headless sway and photographs it from outside with `grim`.

## Run it

Only in a throwaway Debian 13 machine. The test needs an ordinary account named `tester` with a made-up password of
lower case letters and digits; it types that password into the lock screen.

```sh
apt-get install --no-install-recommends kwin-wayland kwin-common kwin-data kwin-style-breeze kwin-addons \
  libkscreen-bin libkf6service-bin libkscreenlocker6 layer-shell-qt qt6-wayland xdg-desktop-portal-kde kde-spectacle \
  milou qml6-module-qtquick qml6-module-qtquick-controls qml6-module-qtquick-templates qml6-module-qtquick-window \
  qml6-module-qtqml-workerscript libgl1-mesa-dri fonts-dejavu-core dbus-daemon dbus-bin sway grim python3 \
  gcc libc6-dev libwayland-dev libwayland-bin wayland-protocols plasma-wayland-protocols pkg-config \
  python3-dbus python3-gi
./build.sh /opt/proof
# as tester, from a readable copy of native/kwin:
TAOS_TEST_PASSWORD=... python3 test_saver_lock.py /opt/proof/taos-saver-proof --runs 20 --shots shots
```

The package list is one that works, not a minimal one. Without `plasma-desktoptheme` (pulled in by `kwin-common`)
the greeter cannot load the taOS lock screen.

Every test can fail: `--red NAME` breaks one thing and the run must end in `FAIL` (names in `test_saver_lock.py`).
Give red runs their own `--shots` folder.

## The idle timers and taos-power

The same build and account, one command each:

```sh
python3 idle_facts.py /opt/proof/taos-saver-proof       # what KWin's idle timers do (probe --inhibit holds an inhibitor)
python3 test_power_kwin.py /opt/proof/taos-saver-proof  # the real taos-power daemon: the kept lock, and lock on sleep
TAOS_TEST_PASSWORD=... python3 test_show_kwin.py /opt/proof/taos-saver-proof   # the picture around the lock
```

In the last one the probe stands in for `taos-saver-host` (`--open`, `--locked`), and
as a full-screen window (`--window`). As `--open` it exits 0 on a key, click or touch and stays on motion.
With `--host <taos-saver-host>` the real picture program takes that place, with the shipped grant. The service hands
it no library paths, so it must find its Qt by its own RUNPATH, as an installed one does.

`fake_login.py` stands in for logind on a system bus of the test's own, so that KWin hears `PrepareForSleep`.

## What it shows about KWin 6.3.6

- Permission goes to a program whose installed `.desktop` file names the interface, matched by real path. KWin also
  honours a file in the account's own data folder, so root ownership of a grant is not something KWin enforces.
- Ask after the layer surface exists and before its first buffer. Earlier is ignored silently; later is a protocol
  error that ends the program.
- A layer surface's own layer decides its height. `top` stays under the lock screen even when allowed; `overlay` is
  level with it, so whichever was raised last is on top.
- The lock screen is raised when it first appears and on every pointer move, click or tap on it. A picture started
  when KWin first says "locked" can be there before the lock screen is, and ends up underneath. Start it, or make its
  window again, once the lock screen is drawn.
- While locked, KWin gives the keyboard to lock screen windows only. Keys do not move the picture out of the way.

## A quirk of the nested setup

KWin's nested backend can commit its output with no damage and wait for that frame to be presented; sway never draws
it and KWin stops painting. The harness runs sway with `WLR_SCENE_DEBUG_DAMAGE=rerender` for that reason.
