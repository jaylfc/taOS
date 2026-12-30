### Changed

- The web Agents app has the new look. Your agents are a list at the side, each row saying in words how the agent is (Running, Paused, Stopped, Error) and which machine it is on. Choosing one opens its page: a header with Message, Start, Resume, Pause, Restart and Stop, and tabs for Overview, Logs, Traces, Persona, Memory, Framework, Permissions, Skills, Messages and Shortcuts. On a phone the list and the page are two full screens.
- Registry, Archived, Base images and Requests are pages of their own, reached from under the list, where Import an existing agent also lives. Their icon-only buttons now carry words.
- Right-click or long-press an agent, a registry entry, an archived agent or a base image for everything that can be done with it.
- Archive, restore, permanent delete, stop, restart, revoke a grant and prune a base image are asked in the app's own dialog instead of the browser's. The dialog stays open while the request runs and shows the reason when the server refuses.
- The deploy and import dialogs hold the keyboard focus, and stay open while an agent is being created. Escape closes an open model picker first.
- The menu row that archives an agent is called Archive, not Delete.
- Assign to project is shown to administrators only, who are the only ones the server lets assign.

### Fixed

- When the agent list cannot be read the app now says so and offers Try again, and keeps the list it had, instead of looking as if you had no agents.
- The persona list says why it could not be loaded and offers Try again, where it used to stop the whole screen.
- An agent in error now offers Start, Restart and Stop, shows the reason when the controller has one, and keeps its Logs. A failed deploy reads Error, not Stopped; as it left no container, its page says there is nothing to start and to archive it and deploy again. Where logs cannot be read the page says why.
- Reading one agent's disk use again no longer removes the other agents' disk warnings.
- A memory limit that is not a whole number of GB is sent in MB instead of being rounded.
- The deploy wizard's memory step can always be changed back: all three modes stay choosable, and Skip memory is the same as Framework only.
- A memory set-up that is refused or fails shows why and offers Try again, says when its progress cannot be read, and becomes the default only once it is done. A deferred download no longer leaves Next switched off.
- The deploy and import steps no longer repeat their titles or the sentence about secrets, and no longer show "unknown" for an empty field.
- Traces that cannot be read say so, and keep the rows already shown.
- Revoke and Reject in the registry ask first and say what stops working.
- The invite dialog says Copied, and gives errors as a sentence.
- Entries of right-click and long-press menus are 44 px tall on phones in every app, and a long menu scrolls.
- Plainer words: the agent page says Memories (and Not counted yet when there is no count), the registry history is History of changes to agents, and status words start with a capital.
- Choosing a persona on a phone or in a narrow window shows the list across the full width and the preview as its own step. The persona picker, the Persona tab and Swap persona have the new look.
- Permissions, Memory, Framework, the taOS agent pages and the Prefetch on boot switch use the new look.
- Skills, Messages, Traces and Requests use the new look.
- The deploy, import, assign and invite forms use the shared field, button and heading styles.
- On a light theme an empty tick box in the Agents app no longer looks filled, and the memory tiers stack on a phone instead of being cut off.
- Restoring an archived agent, from Agents or from Messages, shows the controller's warning when it sends one.
