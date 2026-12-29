### Added

- Native desktop: a second desktop view, the **overview**. Instead of icons, the desktop can show a board of live widgets drawn on the desktop layer, under every window: the time and date with the weather (or a compact Set location button until this computer has one); what needs you (decisions waiting for an answer, and unread alerts meant for you: warnings, failures, grant requests, direct messages, backup, updates and security, never the fleet's task-board activity, which stays in Activity; with nothing waiting it simply says you're all caught up); this computer (processor load and threads, memory, and every graphics card it has, whatever the mix of vendors, with load, memory and temperature where the card reports them, and a quiet Display tag on the card that drives the screen); your agents and what each is doing; the devices of your cluster, which are online and how busy (the controller's own worker is shown as Controller); the apps you have open, grouped by app group, with a click to bring one forward; storage (each disk's use, container storage pools, and whether automatic backup is on); and quick actions (open Apps, Activity, Decisions or Settings, or lock the screen).
- Switch views from the new desktop view item in the bar (four tiles, outlined while icons show and filled while the overview shows; its tooltip names the shortcut), with Meta+Alt+O, or with `taos-overview-desktop toggle`. The shortcut is registered with the compositor's shortcut service, so it can be changed in the shortcut settings like any other.
- The board fits every screen and uses its full width: one column on a narrow output, two on a laptop, three at 1920 pixels and five at 3840, packed so the columns end at similar heights, and it grows the text and spacing on large outputs so it reads from a normal distance. Cards are frosted glass (a strongly blurred, tinted cut of your wallpaper, so the text sits on a calm surface with WCAG AA contrast) and follow the theme, dark and light, and the reduce motion setting.
- Live without polling storms: everything updates only while the overview is shown. Local readings come straight from the computer (every 2 seconds, disks every 30 seconds on their own thread so a slow drive cannot freeze the board); controller data arrives on the events stream, filtered to the kinds the board shows and coalesced, with a 30 second refresh as a safety net.
- Choose which widgets show: `taos-overview-desktop widgets list`, `widgets show <id>` and `widgets hide <id>` (stored in `~/.config/taos/overview.json`). Moving and resizing widgets is planned for a later release.
- Agents and screen readers see the same board: every card is an accessible group with a one-line summary, and `taos-overview-desktop board` (or `board --json`) prints what the board shows now, from `$XDG_RUNTIME_DIR/taos/overview-board.json`.
- The view setting is shared: the top-level `mode` key of `~/.config/taos/desktop.json`, `icons` or `overview`. A missing file, key or unknown value means icons, so nothing changes for anyone until they switch. Every writer keeps the other keys in the file.

### Changed

- The window engine's writer of `~/.config/taos/desktop.json` now keeps keys it does not own. Before, switching a workspace between desktop and tiling style rewrote the file with only its own keys and would have dropped the desktop view setting.
- The KWin desktop profile starts `taos-overview-desktop` with the rest of the shell. It stays hidden and costs only a file watch while the desktop shows icons.
- The native bundle build now stops if anything the desktop session starts is missing from the bundle, so an update cannot silently take the overview desktop (or another piece) away.

### Upgrade and rollback

- No action needed: the desktop keeps showing icons until you switch. To go back to a build without the overview, remove `taos-overview-desktop` from `TAOS_SHELL_COMPONENTS` in the session profile `/opt/taos/kwin/shell.env` (an update writes it again); the `mode` key left in `desktop.json` is ignored by older builds.

### Known limitations

- The weather shows only once this computer has a location and a fresh forecast cache. Until then the card shows Set location, which opens Settings at a search for weather; Settings has no weather location page yet.
- Graphics cards that report neither load nor clock speed show their name with "Not available". Intel graphics report clock speed, not load, and say so.
- The bar item is in the standard bar style; the strip style does not show it yet. Use Meta+Alt+O or the command line there.
