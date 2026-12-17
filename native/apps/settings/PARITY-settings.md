# Settings: parity with the web app (18 sections)

Native app id `my.taos.settings`, binary `taos-settings`.
Deep link: `taos-settings --section <id> [--setting <id>]` (second launch navigates the running window);
`taos-settings --subject <kind>:<id>` opens one app, engine, model or app in an app group (`groupapp:<app id>`) on
Graphics & memory; `appgroup:<group>` opens the group's app, or lists its apps when it has several.

| Web section | Native | State |
| --- | --- | --- |
| Account | planned (Accounts and people) | not started |
| System info | About (device, OS, CPU, memory, storage, taOS version from /api/version, link to Activity) | working |
| Wi-Fi | Network and Bluetooth (bar's NmClient: switch, join, forget, disconnect) | working when NetworkManager runs |
| Bluetooth | same page (bar's BluezClient: power, pair, connect, forget; an installed plugin's `settings.panel`, for example AirPods, is drawn under the device) | working when BlueZ runs |
| Storage | About shows free/total only; full page planned | partial |
| Memory | planned | not started |
| Backup and restore | planned | not started |
| Updates | planned (status, check; install via controller route) | not started |
| Advanced | omitted (web text only) | n/a |
| Keyboard shortcuts | Desktop and windows (read only table) | working |
| Accessibility | reduce motion shown disabled (no per person store yet) | disabled |
| Desktop and dock | Dock (dock.json) and Desktop and windows (desktop.json default mode) | working |
| Users | planned | not started |
| Themes | Appearance (theme engine: mode and theme, live) | working |
| Logs | planned | not started |
| Notifications | planned | not started |
| Lock screen | Lock and screen (display off, password delay, sleep, lock now, media and dimming; power.json read by the taos-power service) | working |
| Demo mode | planned, only when available | not started |
| Native first: Display | Displays (refresh, scale, recommended, 10 s keep or revert; resolution read only; arrangement diagram later) | working, partial |
| Native first: wallpaper, keyboard, navigation | planned | not started |
| Native first: Sound | Sound (output and input devices, volume, mute) | working when the sound server runs |
| Native first: Controller | Controller (shows the controller this device is signed in to; "switch" signs in to another one with address, user and password, then every native app follows; the password is never stored; `Session::switchController`) | working |
| Native first: Apps | Apps (web apps: open, rename, clone with the sign-in, clear data, remove; container apps listed, removed in the Store; taOS's own apps) | working |
| Native first: Graphics & memory | cards with live memory use; per app, engine, model and app in an app group: Any card or chosen cards, memory limit (models and apps in app groups), VRAM budget and Combine memory shown as coming later; applies through /api/gpu/placement or `taos-appgroups placement set\|clear <app-id>` after a confirm | working (apps in app groups need the taos-appgroups placement verb from #4837; cards are matched by uuid through `placement get --json`) |

Missing from other components: see the commit report (window buttons key in appearance.json, a persisted reduce
motion key, a public resolution setter on DisplayController, a standalone shell models library).
