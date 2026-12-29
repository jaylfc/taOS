### Added

- **Screensaver program for the taOS desktop (`taos-saver-host`).** It shows the screensaver picture on every
  monitor, including one plugged in later. Unlocked, a key, a click or a tap closes it and that input reaches no app;
  moving the mouse only shows one close button, which fades away again. Locked, it shows above the lock screen and
  takes no input at all, so your password goes to the lock screen as always. It runs at the lowest priority, keeps to
  the graphics chip that drives the display, and stops at once when taOS ends it. The desktop installer puts it in
  place; installing it does not start it. Tested in a nested desktop session on software
  graphics, on its own and together with the service that starts it and locks the PC, not yet on a real screen.
