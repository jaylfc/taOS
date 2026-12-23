# Overview desktop (`taos-overview-desktop`)

The desktop has two views: **icons** (the desktop icons layer) and **overview**, a board of live widgets
drawn on the desktop layer, under every window. This component is the board and its command line.

## The view setting (shared contract)

One file, one key, read by every part that cares:

* File: `~/.config/taos/desktop.json` (`$XDG_CONFIG_HOME/taos/desktop.json`; `$TAOS_DESKTOP_CONFIG` overrides
  the path, the same variable the window engine uses for this file).
* Key: top-level `"mode"`, `"icons"` or `"overview"`.
* A missing file, a missing key or any other value means **icons**.
* Writers read the file, change only `mode` and write it back atomically, keeping every other key (the window
  engine keeps `default` and `workspaces` in the same file, and its writer keeps `mode`).
* Readers watch the folder and re-read on change (debounced by 50 ms); nobody polls.
* One implementation: `native/shell/common/desktopview.{h,cpp}` (`DesktopView`, `DesktopViewFile`).
* The icons layer shows itself in `icons` and hides in `overview`; this board does the opposite.

Note: the window engine's `taos-window subscribe` events also carry a field called `mode` (desktop or tiling
per workspace). That is a different thing; the view key is the top-level `mode` in the file only.

## Switching

* The bar: the four-tile item left of the display item (outlined in icons, filled in overview). Its accessible
  name says the current view; activating it toggles.
* Meta+Alt+O: registered by this component with the compositor's global shortcut service (kglobalaccel,
  component `taos-overview-desktop`, action `toggle`). Rebind it in the compositor's shortcut settings.
* The command line (also the agent path):

```
taos-overview-desktop get                    prints icons or overview
taos-overview-desktop set icons|overview
taos-overview-desktop toggle                 prints the new view
taos-overview-desktop widgets list [--json]  ids, titles and whether each is shown
taos-overview-desktop widgets show|hide <id>
taos-overview-desktop board [--json]         what the board shows now (exit 3 before the board first showed)
```

With no arguments (or `run`) it is the session component.

## The board

One layer-shell surface per output (layer BOTTOM, all edges, exclusive zone 0, keyboard on demand,
namespace `taos-overview-desktop`), created when the view becomes overview and destroyed when it goes back to
icons, so the icons view costs nothing but the file watch. Widgets sit in a masonry grid: one column on a narrow
output, two on a laptop, three at 1920, five at 3840 (columns of at least 520 zoomed pixels share the full
width), packed so the columns end at similar heights while each column keeps the widget order; large outputs
scale the board up to 1.25 times. Each card cuts its frost from a copy of the wallpaper loaded at a
twenty-fourth of the output size, blurs it, and lays the theme's tint and ground over it, so small text keeps AA
contrast. Cards follow the theme (Style tokens, dark and light, reduce motion).

Widgets (ids for `widgets show|hide`): `clock` (time, date, weather, or a Set location button), `attention`
(pending decisions and unread alerts meant for the person: warnings and failures, grants, direct messages,
backup, updates, security; task-board activity is left to Activity), `machine` (this computer: processor, memory, every graphics card), `agents`, `cluster`,
`apps` (open windows grouped by app group), `storage` (disks, container pools, backup), `actions`.
Which are shown lives in `~/.config/taos/overview.json` (`$TAOS_OVERVIEW_CONFIG`).

Data and cadence (only while the board is shown):

* This computer: `/proc` every 2 s, disks every 30 s on a worker thread (a hung mount cannot stall the board).
* Graphics cards: found in `/sys/class/drm` (any mix of vendors, none hard-coded). AMD load and memory from
  sysfs, Intel clock speed from sysfs, NVIDIA from `nvidia-smi` every 5 s (killed if still running at the next
  tick). Names come from the controller's worker record when it has one.
* Container pools: `incus storage list` every 60 s.
* The controller (agents, cluster, decisions, notifications, backup): the signed-in session in
  `$XDG_RUNTIME_DIR/taos/session`, fetched every 30 s and on the events stream, filtered to notification,
  decision, agent and worker events and coalesced. Signed out or unreachable shows a plain line in each card.

## Agent and accessibility path

Every card is an accessible group whose description is its one-line summary; rows carry names and values.
The same summaries and rows are written (throttled, at most once a second) to
`$XDG_RUNTIME_DIR/taos/overview-board.json` and printed by `taos-overview-desktop board`.

## Tests

* `test_ovd_sources`: proc parsing, unknown values, the mount filter, graphics card discovery on a fixture
  sysfs tree (mixed and none), PCI address forms, the controller shapers, pools, the widget file, the board
  file, app grouping, the events-stream filter, which notifications are for the person.
* `test_ovd_cli`: the view round trip, widgets, the board before the first show, usage.
* `ovd-qml-loads` (`ovdshot --check`): loads the board offscreen with fixture data and fails on any QML
  warning or a missing widget. `ovdshot --size WxH --theme id --variant dark|light --out file.png` renders it.
* `tests/test_distro_native_bundle_components.py`: the installer, the bundle packer and
  `native/ci/check-bundle-components.py` with stand-in binaries: a bundle without `taos-overview-desktop` fails.
  The `native-bundle` CI job runs the same check on the real archive.
* `common/test_desktopview`, `window/test_windowcore` (`modesWriteKeepsOtherKeys`): the shared file.

## Install

The KWin session profile (`/opt/taos/kwin/shell.env`) starts `taos-overview-desktop`; `native/install-desktop.sh`
installs the binary into `/opt/taos/shell/bin` with a wrapper in `/usr/local/bin` when the shell build has it.

## Not done yet (phase 2)

Edit mode (drag, resize, add from a gallery), per-output layouts, widget plugins, a strip-style bar item,
the weather location picker, history graphs, actions on rows (answer a decision in place).
