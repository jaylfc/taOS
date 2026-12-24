### Added

- Native Projects app: you can now create a project. Until this change the app could only show projects made on the
  web. Press "New project" at the foot of the sidebar, "New project" at the top of the project list on a phone (tap
  the project's name to open it), or the button shown when you have no project yet. Ctrl+Shift+N does the same.
- The form asks for a name, a short name and an optional description. The short name is made from the name as you
  type and you can change it; it is used in links and for the project's folder and cannot be changed afterwards.
  The new project opens on its board as soon as it exists.
- If the name or the short name is taken, the form says so under that field and offers free ones as buttons. Other
  refusals are written in plain words and nothing you typed is lost.
- On a phone the form is a full screen with Cancel and Create at the top, clear of the on-screen keyboard.
- Agents and scripts: `taos-projects --new-project` opens the form. Creating a project is `POST /api/projects` with
  `{name, slug, description}`, which the controller accepts from a signed-in person only, not from an agent token.
- Not yet in the native app: adding starting elements while creating a project (the web's "Add elements" step).
