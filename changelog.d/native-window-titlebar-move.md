### Fixed

- Native desktop: dragging a window by its title bar moves it. Before, the upper half of the bar (the top 18 px of
  34, and its left 26 px) started a resize instead, in every window with the taOS title bar, Chromium web apps
  included. Resizing from the top now starts only in the top 3 px of the bar; the corners, the sides, the bottom and
  the close, minimise and maximise buttons work as before. taOS apps that draw their own title bar follow the same
  3 px rule. Takes effect after the desktop update and signing out and in again. No setting or data changes.
