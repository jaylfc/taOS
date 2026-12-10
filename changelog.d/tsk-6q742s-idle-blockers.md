### Added

- **Idle blockers: see who keeps the screen awake (tsk-6q742s).** New session service `taos-idle-watch` (native/shell/idlewatch) reads the Wayland idle-inhibit state (the ext-idle-notify feed from the KWin bridge) and the systemd-logind inhibitor list, and names exactly what is holding the screen on.
- New CLI: `taos-idle-watch status --json` prints the machine-readable report; `taos-idle-watch overnight-report` prints the daily health-check line "screen did not sleep last night: kept awake by X" (empty when the screen slept).
- New D-Bus interface `org.taos.IdleWatch` (statusJson, status, blockers, idleState, screenStaysOn, setAppsAllowed, setAppIgnored) that the Settings page and the bar both render from.
- Settings > Power & display shows the blockers, the owner-report line, and the "ignore app" master switch; the bar shows a coffee-cup indicator (full while the screen stays on, empty when it can sleep) whose accessible name carries the owner-report line and which opens Settings > Power & display on click.
- The idle chain (swayidle -> lock -> dpms-off) is unchanged; this only adds visibility. Closes the gap where the taosdesktop monitor stayed on overnight because something held an inhibitor and nothing reported who.
