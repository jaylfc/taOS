# Projects: new project form

Not a tab. `NewProject.qml` is the form, `src/createengine.*` holds everything it does, and `src/boardadopt.cpp`
is how the board takes up the project it made. `Main.qml` owns the one form; the sidebar, the phone's project list
and the empty state only raise `newProjectRequested`.

- **Where:** "New project" at the foot of the sidebar (a plus when the sidebar is folded to icons), at the top of a
  phone's project list, and in the screen shown when there is no project. A window from 700 px wide gets a dialog,
  a narrower one a full sheet with Cancel and Create at the top.
- **Keys:** `Ctrl+Shift+N` opens it, `Tab` walks it, `Enter` in a one-line field creates, `Escape` cancels. While
  the request is out the form cannot be closed.
- **Short name:** made from the name (lowercase Latin letters and numbers, accents dropped, one dash between words,
  63 characters at most) until you type your own. The controller's rule is `^[a-z0-9][a-z0-9_-]{0,62}$`.
- **Route:** `POST /api/projects` with `{name, slug, description}`. A 409 with `field` and `suggestions` is shown at
  that field; a 409 without them, 403, 422, 500 and no answer each say what happened in plain words.
- **Agents:** `taos-projects --new-project` opens the form. Fields: `projectName`, `projectSlug`,
  `projectDescription`; buttons: `createProject`, `cancelProject`, `suggestion-<value>`. The route takes a person's
  session only.
- **Sign-out** closes and empties the form; a late answer is dropped.

Test: `tests/tst_projects_create.cpp` (`ctest -R apps_tst_projects_create`) against `tests/fake_create.py`.
`TAOS_CREATE_SHOTS=<dir>` saves its pictures.

| Web (`CreateProjectDialog.tsx`) | Native |
|---|---|
| Name, short name, description | yes |
| Short name follows the name | yes, and accents are dropped instead of split |
| "Add elements" second step | yes: rows of name and kind sent one after another; a refused one keeps the form, with "Try again" and "Open project" (the web opens the project and drops what failed) |
| Taken name: raw error text | said at the field, with the free names as buttons |
