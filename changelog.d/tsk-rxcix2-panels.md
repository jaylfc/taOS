### Changed

- **The network, Bluetooth, sound and display panels have the new look** (native desktop), in the top bar's menus and in
  the dock's quick settings alike. Rows are rounded tiles with a round icon, name and state; the chosen one is tinted in
  the accent colour and ticked. Volume and microphone use the thick slider with the mute button on it. A choice of a few
  values (scale, refresh rate, Music or Calls, appearance, window buttons) is one segmented control. Panels are wider
  (392 px), with a larger corner radius; long lists scroll inside them.
- **Network and Bluetooth are two pages**, each with its switch at the top. In the dock the Bluetooth tile opens the
  Bluetooth page; in the bar the network menu has a "Bluetooth" row that leads there and a back button that returns.
  Keyboard: Tab reaches every control, Enter or Space presses it, Delete forgets or disconnects, Escape closes.

### Added

- **Brightness on the display page**, when the screen or a backlight can be set. The same from a terminal or an agent:
  `taos-display brightness [percent]`.

### Known limitations

- There is no Night light switch: nothing in the desktop drives one yet.
- Scale and refresh rate show only where the display controller can set them (sway), as before.
- No upgrade steps.
