# Native Projects app: agent manual pages

One page per part of the native Projects app (`native/apps/projects/`). Each tab card adds its own page here
(`files.md`, `lists.md` and so on) when its tab is built. This folder is **not compiled** into
`docs/taos-agent-manual.md`, which is at its size limit, so read it in the repo.

## Start the app on a project and a tab

    taos-projects --project <project id> --tab <tab id>

Tab ids: `board`, `overview`, `messages`, `files`, `canvas`, `lists`, `notes`, `routines`, `decisions`, `activity`,
`timeline`, `members`, `settings`. Only `board` is built today: a tab that is not built opens the default tab and
logs one line. A second launch sends the same flags to the running window. More flags are in `native/README.md`,
"Projects tabs".

## What an agent can and cannot do here

- The app signs in with a person's session. It has no flag for an agent token.
- Reading one project (`GET /api/projects/{id}`), which the app does for every tab, is for a signed-in person today
  and refuses agent tokens. Agents use the task routes their scopes allow (`project_tasks`).
- Signing out, or a session that ends by itself, makes the app forget the project, the cards, the members and every
  tab page. Launch flags that were in use are dropped with them; a launch made while signed out is kept for whoever
  signs in next.
