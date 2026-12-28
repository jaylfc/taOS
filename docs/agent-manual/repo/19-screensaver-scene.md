# Screensaver picture (scene core)

<!-- How the screensaver picture is computed. NOT compiled into the agent
manual (it is at its size limit); read it in the repo, the way
repo/15-content-blocks.md is. -->

The shared scene core (`shared/scene/`) is the math of the screensaver picture. On the native desktop `taos-saver-host` (`native/scene/`) draws it, started by `taos-power`. It shows the signed-in person's own agents: it gets a screensaver key from the computer's sign-in service and reads `GET /api/saver/v1/activity` of their hub every 2 seconds. Nobody signed in, a computer that is not linked, or a hub that does not answer: the picture plays without agents, and nothing on it says so. The web desktop does not draw it yet.

The person decides what it may show in Settings > Lock and screen, for each computer and account: "Show my agents", and "While locked, show" (everything, which is the default, names and cards without messages, or nothing readable). The hub stores the choice (`GET /api/settings/cluster-sso/savers`, `PUT /api/settings/cluster-sso/savers/{node_did}/{local_uid}`) and takes only the person's own signed-in session for it: an agent cannot change it.

When the picture is running, these rules hold:

- An agent is in the picture only when that agent is marked `activity_shown`. A missing mark means the agent is not there. An event that names them as one end is not drawn either.
- The web is one round ball that turns in the middle, as wide as it is high within 5 percent at every moment. Every agent, service and model is a fixed point of it and turns with it.
- A message is a pulse from the feed, played 5 seconds after `at` on the controller's clock. It runs along the links from the sender, through `via` when there is one, to the receiver. The points it passes light up and the orbs flash. A missing end means no pulse.
- A new news card makes its agent send out small sparks. Small faint sparks also pass between agents as decoration; they are not messages. Reduced motion shows no pulses, flashes or sparks.
- What may be read is chosen per computer and person on the hub (`docs/agent-coordination.md`), once for open and once for locked. Locked starts as `all`, the same as while open, for everybody. A picture that has been given no level shows no names and no text.
- Nothing in the picture stands still. There is no drawn clock in this package. Time is an argument, not a piece.
- A decoration spark never starts or ends on a service hub.

To see the screensaver as it is on the screen now, also while the computer is locked, run `taos-power picture FILE.png` as the signed-in account on that computer. It holds the screensaver only, never the desktop or the lock screen, and may show names and messages, so treat the file as private. It fails when the screensaver is not on.

A contributor who is changing the picture should read `docs/scene-core.md`.
