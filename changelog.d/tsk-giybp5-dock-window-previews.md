### Added

- Window previews in the native dock. Rest the pointer on a running app and one panel shows each of its windows with its title; click a window to bring it to the front (a minimised one comes back), or close just that window with the button on its card or a middle click. Pointing along the dock changes the panel at once, many windows fold into rows and scroll, and a locked screen or a focused full-screen window shows nothing.
- Keyboard: Super+D, move to the app, press the arrow away from the screen edge; arrows walk the windows, Enter chooses, Delete closes, Escape goes back.
- Settings > Dock has a switch and a delay for previews; the same from a terminal or an agent with `taos-dock set previews true|false` and `taos-dock set previewDelay 0..2000`. Agents act on windows with `taos-window focus` and `close`.
- `taos-window list --json` now also gives each window's `uuid` and `no_capture`.

- Known limitation: the cards show the app's icon instead of a picture of the window. KWin only gives pictures to programs it has been told to allow, and that permission for the dock is not part of this change. The sway session shows no previews, because its lock state cannot be read.

### Security and privacy

- Nothing is shown and no window is asked for while the screen is locked, or when the lock state cannot be read. Pictures are held in memory only, at most 440x264 each, only while the panel is open; none is written to disk, logged or sent anywhere. A window that asks not to be captured shows its app icon.

### Upgrade

- Nothing to do. `dock.json` gains two keys, `previews` (default true) and `previewDelay` (default 450 ms); a file without them, or with broken values, means on with the usual delay.
- Native desktop only. The web desktop and the phone are not changed by this; there is no top dock position, and the taskbar style has no previews.

