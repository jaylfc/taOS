### Changed

- Notifications: when an agent claims or closes a project task, the project's owner and admins each get one bell entry naming the agent, the task and the project ("@grok claimed 'Fix login' on taOS"), and a press on the entry opens the task. Several claims, or several closes, on one project within a minute collapse into one entry ("2 tasks closed in <project>"). A claim and a close on one project in the same minute make two entries. Creating, releasing, reopening or updating a task no longer notifies. Linking or syncing a GitHub repository changes cards without notices.

### Fixed

- Notifications: a task claim or close whose first audience member muted the event no longer loses the webhook -- the webhook now posts once per event for every actor, before any row is written.
- Notifications: what the owner does by hand (claiming or closing a task without an agent) no longer raises a bell entry for the owner; the webhook still fires.
