# Screensaver picture (scene core)

<!-- How the screensaver picture is computed. NOT compiled into the agent
manual (it is at its size limit); read it in the repo, the way
repo/15-content-blocks.md is. -->

The shared scene core (`shared/scene/`) is the math of the screensaver picture. This change does not start a screensaver, draw one, or add a route. A later package supplies the live feed, and a later one draws the pieces. If someone asks whether the picture is on their screen today, say that the picture math is in the tree and the screen itself is not wired up yet.

When the picture is running, these rules hold:

- An agent is in the picture only when that agent is marked `activity_shown`. A missing mark means the agent is not there. An event that names them as one end is not drawn either.
- The picture does not invent traffic. A comet is a pulse from the feed, played 5 seconds after `at` on the controller's clock.
- When the feed says `view: "locked"`, the picture has no names and no cards. Otherwise names are drawn only when the `names` option asks for them, and cards unless the `cards` option turns them off. The scene core does not read a level.
- How much a computer may show while it is locked is decided before the feed reaches the scene core: the controller applies the `locked_level` of that computer and person (`all` by default, `names`, or `none`) to what it sends. See the screensaver part of `docs/agent-coordination.md`.
- Nothing in the picture stands still. There is no drawn clock in this package. Time is an argument, not a piece.
- A decoration spark never starts or ends on a service hub.
- A model has a node when it was asked in the last hour, or when it is the newest model of its (agent, route) for an agent the owner shows; at most twelve are shown, chosen by recency and returned sorted by model id. An older model of an agent that changed its model leaves the picture after its hour. A model otherwise leaves only when the owner hides it or its agent is switched off or stopped; while the agent is shown, the model stays even after its last answer is older than the hour. The session and empty routes count for that stay rule only when the device holds the session permission.

A contributor who is changing the picture should read `docs/scene-core.md`.
