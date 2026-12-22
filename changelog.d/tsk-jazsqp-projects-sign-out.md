### Fixed

- Projects (native app): signing out now forgets the project you were in. The board, the open card, the project
  list, the Members panel, the tab pages, your filters and the cards cached on this device are all cleared, and
  the same happens when a session ends by itself. Whoever signs in next sees their own first project, and the app
  never asks the controller for yours.
- Projects (native app): before, a plain sign-out left the cached boards on the device and the previous project in
  memory. No action is needed to upgrade; the cache is rebuilt the next time you open a board.
- Projects (native app, phone): a tab hidden behind Search or My work no longer counts as on screen, so it does no
  work there. From Search, the Board button at the bottom now returns to the tab you were on; press it again for
  the board.
- Projects (native app, narrow window): after My work, the Board button returns to your project even when the
  window was made narrow after the project was chosen.
- Projects (native app): the tab row measures its labels again when the font it draws with changes. No shipped
  theme changes that font in the native apps yet.
- For contributors and agents: a tab page can read `context.elementSlug` beside `context.elementId` (both empty for
  now), `create/tab.cmake` is ready for the new project form, and `tests/shots.sh ... tab <id>` also takes
  3840x1200 and can repeat per theme with `THEMES`. Start the app on a tab with
  `taos-projects --project <id> --tab <id>` (see `docs/agent-manual/projects/README.md`).
- Known limit: clearing happens while the app is running. If it was closed while signed in and somebody else
  signs in the next time it opens, the first view can still come from the previous person's cache on this device.
- Projects (native app): leaving My work opens the project you had open before it (or the first one in your list), also
  after the window was made narrow, instead of saying you are not a member.
- Projects (native app): a claimed card no longer loses its holder when a slow answer to an earlier, refused attempt
  arrives after the new one.
