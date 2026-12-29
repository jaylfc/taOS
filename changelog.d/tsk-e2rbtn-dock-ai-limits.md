### Added

- Native dock: a click on the AI limits island now opens a panel instead of Activity. For each plan it shows what is
  left, when it resets, how old the figure is, and one bar for each window (5 hours, week) with a mark where even use
  would be now. Old figures are marked as old. When it has no figures it says why in one sentence: reading, not signed
  in, controller not reachable, not allowed, not reported by this controller, switched off, or nothing current.
  Escape, a click outside or a second click closes it; Up, Down and Tab move between the plans.
- "Runs out about ..." appears only when there is enough to go on: a recent figure, at least a tenth of the window
  passed, at least 5 % used, and an estimate before the reset. "Lasts at this pace" on the same conditions. Otherwise
  nothing is guessed.
- One notification when a plan's window is nearly used up (above 92 % used) and one when it is back. One per window,
  also after a restart of the dock; never while the screen is locked, never from an old figure. Do Not Disturb applies.
  The dock only asks while it is on screen, so an auto-hidden dock warns when it next shows and a dock in taskbar mode
  does not warn.
- The island can show numbers or names instead of rings: Customise the dock, Look, AI limits, or
  `taos-dock set limitsStyle rings|numbers|names`. A dock on the side always draws rings.
- Agents and terminals: `taos-dock activate metrics:limits` opens or closes the panel; `taos-dock limits [--json]`
  prints the same figures (nothing while locked). In taskbar mode there is no panel and the command opens Activity.

### Changed

- The colours of the AI limits rings: warning above 80 % used or when a plan would run out before its reset, danger
  above 92 % used, grey for an old figure. Before, a ring turned to the warning colour below 45 % left.
- A press on the AI limits island no longer opens Activity.

### Upgrade notes

- Nothing to do. The new `limitsStyle` key in `~/.config/taos/dock.json` defaults to `rings`; delete it to roll back.
  The warnings are remembered in `~/.local/state/taos/dock-limits.json`.
- AI limits still need a controller with `GET /api/ai-limits` and have to be switched on there.
