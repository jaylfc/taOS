# Screensaver picture (scene core)

<!-- How the screensaver picture is computed. NOT compiled into the agent
manual (it is at its size limit); read it in the repo, the way
repo/15-content-blocks.md is. -->

The shared scene core (`shared/scene/`) is the math of the screensaver picture. On the native desktop `taos-saver-host` (`native/scene/`) draws it, started by `taos-power`. It shows the signed-in person's own agents: it gets a screensaver key from the computer's sign-in service and reads `GET /api/saver/v1/activity` of their hub every 2 seconds. Nobody signed in, a computer that is not linked, or a hub that does not answer: the picture plays without agents, and nothing on it says so. The web desktop does not draw it yet.

The person decides what it may show in Settings > Lock and screen, for each computer and account: "Show my agents", and "While locked, show" (everything, names and cards without messages, or nothing readable, which is the default). The hub stores the choice (`GET /api/settings/cluster-sso/savers`, `PUT /api/settings/cluster-sso/savers/{node_did}/{local_uid}`) and takes only the person's own signed-in session for it: an agent cannot change it.

When the picture is running, these rules hold:

- An agent is in the picture only when that agent is marked `activity_shown`. A missing mark means the agent is not there. An event that names them as one end is not drawn either.
- The picture does not invent traffic. A comet is a pulse from the feed, played 5 seconds after `at` on the controller's clock.
- What may be read is chosen per computer and person on the hub (`docs/agent-coordination.md`), once for open and once for locked. Locked starts as `none`: no names and no text.
- Nothing in the picture stands still. There is no drawn clock in this package. Time is an argument, not a piece.
- A decoration spark never starts or ends on a service hub.

A contributor who is changing the picture should read `docs/scene-core.md`.
