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
- A list that changes under a pointer you moved earlier and then left resting (results that arrive late or in a
  new order, an app installed or removed while the menu is open) no longer moves your selection either: the
  same result or app stays selected while it is still in the list, and the pointer is hidden until you move it
  again. That also applies when your own click changes the list, such as switching the app list between
  Category and A-Z. Scrolling with the wheel is not such a change.
