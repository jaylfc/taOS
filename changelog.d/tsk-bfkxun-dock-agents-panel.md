### Added

- Native dock: a click on the agents island now opens a panel with your agents instead of the Agents app. Each line has
  the agent's name, its state in words and, while it works, the kind of its last step. Agents waiting for your answer
  come first, and the island turns amber and says how many wait (on a side dock, as a badge on the icon). "Open
  Agents" in the panel opens the app. In taskbar mode `taos-dock activate metrics:agents` opens the Agents app.
- From the panel you can pause, resume, stop and start an agent (only what fits its state), message it, or open it in
  the Agents app. Stop asks first and names the agent; its button is in the danger colour.
  A refusal from the controller is written on that agent's line.
- The panel says plainly when it is loading, when you are not signed in, when the controller cannot be reached and when
  you have no agents. It shows and reads nothing while the screen is locked or a full-screen window is in front.
- Keyboard: Super+D, the agents island, Enter; arrows and Tab move, Menu or Shift+F10 (or right click) opens a line's
  actions, Escape closes. Every control has a name for screen readers.
- `taosctl agents pause|resume|start|stop <name>` does the same from a terminal or for a script; `taos-dock activate
  metrics:agents` opens the panel.

### Changed

- Building `taos-dock` from source now needs a Rust toolchain, as the native apps already did: the dock carries the
  same controller client. An installed system needs no new library.
- The panel does not show what task an agent is on, only the kind of its last step. Restart stays in the Agents app.
- The agents island still hides when you have no agents or the controller does not answer (as before).

### Fixed

- Native dock: it could crash while closing if the pointer was resting on it.
- Quick settings did not close on Escape, on a click outside or when asked for again. It does now, and a dock that hides
  stays shown while it is open.
