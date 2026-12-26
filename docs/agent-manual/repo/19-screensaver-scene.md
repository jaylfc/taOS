# Screensaver picture (scene core)

<!-- How the screensaver picture is computed. NOT compiled into the agent
manual (it is at its size limit); read it in the repo, the way
repo/15-content-blocks.md is. -->

The shared scene core (`shared/scene/`) is the math of the screensaver picture. This change does not start a screensaver, draw one, or add a route. A later package supplies the live feed, and a later one draws the pieces. If someone asks whether the picture is on their screen today, say that the picture math is in the tree and the screen itself is not wired up yet.

When the picture is running, these rules hold:

- An agent is in the picture only when that agent is marked `activity_shown`. A missing mark means the agent is not there. An event that names them as one end is not drawn either.
- The picture does not invent traffic. A comet is a pulse from the feed, played 5 seconds after `at` on the controller's clock.
- While the computer is locked, the picture shows what its person allows there: everything (the default), names and cards without messages, or nothing readable. When the controller gives no level, nothing readable is shown.
- Nothing in the picture stands still. There is no drawn clock in this package. Time is an argument, not a piece.
- A decoration spark never starts or ends on a service hub.

A contributor who is changing the picture should read `docs/scene-core.md`.
