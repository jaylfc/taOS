### Fixed

- **The dock shows a window with the place it really runs in.** With the same app installed on the computer
  and in an app group (a container), for example Chromium in both, the window of the one on the computer was
  labelled with the group's name, and pinning it pinned the group's copy. Each now has its own dock item,
  label, pin, "Remove from Dock" and "New window", on the dock and in the Workbench taskbar. Nothing to set
  up: the change applies from the next sign-in after the update.
- **How it knows:** the KWin window bridge reads each window's process. `taos-window list --json` now has a
  `location` field per window ("host", "app-group:<name>", "container:<name>", or "" when it cannot be
  known), which agents can read too. Apps that are open in a group need no restart.
- **Running apps on the overview desktop:** a window that matches no app and whose place is not known is
  listed under "Place not known" instead of "This computer".
- **Limits:** where the place is not known (the sway session) the dock behaves as before. A window of a place
  with no launcher for that program cannot be pinned. The launcher's list of open windows still picks its icon
  by program name alone.
- **Follow-up:** the dock's own window list always has the `location` field, empty when the place is not known,
  the same as `taos-window list --json`. `install-window-fit.sh back` now also removes the file that reads the place.
