### Added

- Native desktop, dock: the AI limits island now shows how much of each AI plan is left, as rings in a round island the height of the others. One plan draws the outer ring, two draw an outer and an inner ring, and with more the two with the least left are drawn. A ring turns to the warning colour below 45 % left. Hover the island for one line per plan, for example "Claude: week 71 % left, resets Thu 10:00; 5 hours 12 % left, resets 17:00", every window with its own reset (a reset today only the time), in your own locale; several plan lines are left-aligned; a reading older than 30 minutes also says how old it is. A screen reader and an agent reading the accessibility tree get the same lines in the island's name. A press opens Activity, and the island can be switched off in the dock's settings or with "Hide from Dock" as before.
- How to get it: the numbers come from the controller (`GET /api/ai-limits`), so the controller has to have that route and AI limits has to be switched on there. Until then, on an older controller, or when signed out, the island stays hidden and nothing else in the dock changes. A window whose reset time has passed is not shown, and no old or guessed number is ever displayed.
- Upgrade: update the desktop as usual; no settings or files change, and rolling back the desktop removes the rings.
- Not yet: the matching lines in the web app's Activity and the on/off switch in the web and native Settings are separate changes.

### Fixed

- Native desktop, dock: after a sign-out, an answer about your agents that was still on its way is now thrown away instead of being shown.
- Native desktop, dock: the grey track of the rings (AI limits and memory) is drawn again when the theme changes between dark and light, also for a ring in the warning colour.
