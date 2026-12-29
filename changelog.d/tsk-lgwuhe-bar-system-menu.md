### Added

- A taOS menu in the native top bar (tsk-lgwuhe). Click the rounded square at the far left: About this computer, Settings, Updates, Store, Recent items (with Clear), Force quit, Sleep, Restart, Shut down, Lock screen and Sign out. A row is only there when this computer can do it, and Restart, Shut down and Sign out ask first. The question waits for you; Escape, Cancel or closing the menu drops it, and the keyboard starts on Cancel. Type a few letters or use the arrow keys to move, Enter to choose.
- A dot on Updates when a newer version of the desktop is offered. The bar asks at most every four hours.
- Force quit: Quit asks an app to close. If its window is still there after about three seconds, the button becomes Force quit, which ends the app and loses anything unsaved. Only the button does it, never a click on the name. A menu opened again starts with Quit. Without the window tool the row opens Activity.
- If something does not work (sleep, lock, sign out, restart, opening an app), the menu stays open and says so.
- Clicking the date and time in the top bar opens the dock's home panel, and type-to-find works in the bar's menus.

### Changed

- The top bar shows the mark without the word "taOS". The app launcher button appears beside it only on a screen without the floating dock.

- Upgrade notes: nothing to do. Agents have the same actions through `taos-window`, `taos-desktop-update`, `loginctl` and `systemctl`, and every button is in the accessibility tree.
- Known limits: the strip bar style keeps its text mark. Force quit needs the window list to give a process id. If the computer is offline when the bar checks for updates, the next check is four hours later.
