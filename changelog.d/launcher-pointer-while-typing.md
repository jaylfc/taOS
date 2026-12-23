### Fixed

- **Launcher search: a resting mouse pointer no longer moves your selection.** If the pointer happened to sit
  over the results while you typed, the list changing under it made the selection jump down to whatever row
  arrived there, and Enter could then open the wrong thing. The pointer is now hidden over the launcher when it
  opens and as soon as you press a key, and hovering does nothing until you really move the mouse (about 4
  pixels, so a little jitter does not count). Move it and it is back at once, and hover works as before. This
  holds for search results, a result's actions, the app menu in every style (including its footer buttons),
  the action menu and the right click sheet.
- Clicking, wheel scrolling and touch work as before, also while the pointer is hidden; a click acts on the
  row under it. The pointer is normal again as soon as the launcher closes. Keyboard use is unchanged, and
  there is nothing to set up.
- Known limit: once you have moved the mouse and left it on a row, results that arrive late can still change
  which row is under it. Pressing any key makes the launcher ignore the resting pointer again.
