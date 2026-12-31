# Settings: parity with the web app (18 sections)

Native app id `my.taos.settings`, binary `taos-settings`.
Deep link: `taos-settings --section <id> [--setting <id>]` (second launch navigates the running window);
`taos-settings --subject <kind>:<id>` opens one app, engine, model or app in an app group (`groupapp:<app id>`) on
Graphics and memory; `appgroup:<group>` opens the group's app, or lists its apps when it has several.

## How it is laid out

The side list holds search and the sections in four groups: This desktop (Appearance, Displays, Dock, Desktop and
windows, Lock and screen), Alerts (Notifications, Sound), Connections (Network and Bluetooth, Controller) and This
computer (Apps, Graphics and memory, Software update, About). A narrow window shows the groups as cards, then the
page with a button back. The group of a section is data in `src/catalog.cpp`; section and setting ids did not change.

Appearance > Lock screen offers the same picture as the desktop (the standard) or one of its own from the installed
pictures; `taos-theme set-lock-wallpaper` is the agent path.

Not built, because no engine can do it yet: choosing your own picture file as wallpaper, adding a Bluetooth device from a
button (nearby devices are still listed and paired), and Reduce motion (shown, not switchable).

| Web section | Native | State |
| --- | --- | --- |
| Account | planned (Accounts and people) | not started |
| System info | About (device, OS, CPU, memory, storage, taOS version from /api/version, link to Activity) | working |
| Wi-Fi | Network and Bluetooth (bar's NmClient: switch, join, forget, disconnect; honest status via `wifiMessage` and `reason`, disabled switch on hardware-off Wi-Fi; a card run elsewhere shows as connected, without a switch) | working when NetworkManager runs |
| Ethernet | Network and Bluetooth (bar's NmClient: one row and switch per cable port under `network.ethernet`, off stays off after a restart, sole-connection confirmation; a separate `network.status` row only when nothing is connected or the settings cannot be reached) | working when NetworkManager runs |
| Bluetooth | same page (bar's BluezClient: power, pair, connect, forget) | working when BlueZ runs |
| Storage | About shows free/total only; full page planned | partial |
| Memory | planned | not started |
| Backup and restore | planned | not started |
| Updates | Software update (this desktop, not the controller): installed version, the newest signed version with its changes, Update, progress, Go back, history; runs `taos-desktop-update` (native/update). "Update everything" updates all machines on the controller. | working for the desktop and for all machines on the controller |
| Advanced | omitted (web text only) | n/a |
| Keyboard shortcuts | Desktop and windows (read only table; not shown on a phone with no typing keyboard) | working |
| Accessibility | reduce motion shown disabled (no per person store yet) | disabled |
| Desktop and dock | Dock (dock.json) and Desktop and windows (desktop.json default mode): position, attached, autohide, minimiseIntoIcon (default false), hideInTiling, previews, previewPictures, previewDelay, size, magnify, gap, zones, zoneStyle, limitsStyle, outputs, pinned, sections, hiddenMetrics | working |
| Default apps | Default apps (mimeapps.list): choose the app for web links, mail, folders, text, pictures, PDFs, videos and music; written to the person's mimeapps.list. Web: not needed, a browser has no apps of the computer | working |
| Window frame | Desktop and windows (auroraerc: style, hideInactive) | working |
| Users | planned | not started |
| Themes | Appearance (theme engine: mode and theme, live) | working |
| Logs | planned | not started |
| Notifications | Notifications (pop-ups: Do Not Disturb, corner, how long, how many, which screens, per-app mute; notifications.json read live by taos-toasts). The web per-event prefs and the controller DND window are not here yet | working, partial |
| Lock screen | Lock and screen (display off, password delay, sleep, lock now, media and dimming; power.json read by the taos-power service) | working |
| OLED | Lock and screen (the `oled` key in power.json: an OLED screen draws the clock, date, counts and ring only for a moment after movement; the saver reads it at start and watches it) | working |
| Demo mode | planned, only when available | not started |
| Native first: Display | Displays (refresh, scale, recommended, 10 s keep or revert; resolution read only; arrangement diagram later) | working, partial |
| Lock and screen | Start screensaver after (saver_start in power.json; note shows real lock time when service counts it) | working |
| Lock and screen | Screensaver, what it may show (per computer account from the hub's own rows: "Show my agents", and "While locked, show" Everything / Names and cards, no messages / Nothing readable; the row is the one of this computer and this account, else the person chooses the computer from a list; a refused save says so on the page) | working |
| Native first: wallpaper, keyboard, navigation | planned | not started |
| Native first: Graphics and memory | cards with live memory use; per app, engine, model and app in an app group: Any card or chosen cards, memory limit (models and apps in app groups), VRAM budget and Combine memory shown as coming later; applies through /api/gpu/placement or `taos-appgroups placement set\|clear <app-id>` after a confirm | working (apps in app groups need the taos-appgroups placement verb from #4837; cards are matched by uuid through `placement get --json`) |

Missing from other components: see the commit report (window buttons key in appearance.json, a persisted reduce
motion key, a public resolution setter on DisplayController, a standalone shell models library).
