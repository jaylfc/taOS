<!-- The native dock's AI limits panel: how an agent does the same things. -->
# AI limits in the native dock

The dock shows how much of each AI plan is left. A click on the island opens a panel with each plan's windows, when
they reset and how old the figure is. The same, without the pointer:

- Read the figures: `taos-dock limits` (or `taos-dock limits --json`)
- Open or close the panel: `taos-dock activate metrics:limits`
- Island as numbers or names instead of rings: `taos-dock set limitsStyle rings|numbers|names`

What to expect:

- The figures are the running dock's. Exit status 1 means nothing may be shown (screen locked or a full-screen window
  in front) or no dock is running. The answer says "paused" when the dock is not on screen or in taskbar mode.
- `state` in the JSON is `ready`, `empty`, `off`, `loading`, `signedout`, `unreachable`, `forbidden`, `missing`,
  `error` or `paused`. Only `ready` has plans.
- A plan marked old was last seen more than 30 minutes ago. Do not present it as current.
- "Runs out about" is an estimate from one reading. When it is absent, make none of your own.
- The controller refuses agent identities on its own route (`GET /api/ai-limits`): these are a person's own plans. Use
  the dock's command on their desktop, and do not ask for their session.
- The dock sends one notification when a window is nearly used up and one when it is back. Do not repeat them.
