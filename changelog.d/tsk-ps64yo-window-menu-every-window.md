### Added
- **The native desktop's top bar has a Window menu for every window**, not only for taOS apps: Minimise, Full Size,
  Move to Desktop, Move to Screen and Close Window, beside the app's name and its menus. It saves hunting for title
  bar buttons, and works for programs that send no menus of their own.
  - Close asks the program, which may ask about unsaved work; nothing is ended by force.
  - A row the window does not allow is greyed and says why. Nothing is shown or acts while the screen is locked.
  - A program that brings its own Window menu keeps its rows, with these below them. In taOS apps these replace the
    two window rows the app listed before.
  - **Keyboard:** Meta+F10, then Left and Right to Window, Down, Right into a submenu, Enter.
  - **For agents:** `taos-bar menu list` and `taos-bar menu press <serial> win.close` (also `win.minimise`,
    `win.maximise`, `win.desktop:<id>`, `win.screen:<name>`).

### Changed
- A screen reader now hears "unavailable" on every greyed row of every menu in the top bar, before the reason.

### Security
- The top bar (`/opt/taos/shell/bin/taos-bar`, no other program) is now granted KWin's window management, through
  the new grant file `my.taos.bar.desktop` in the desktop session package. Spectacle already had the same
  interface.

### Upgrade notes
- The grant comes with the session package, the bar with the desktop update: both are needed. If the Window menu
  does not show after updating, sign out and in again. To roll back, remove the grant file and sign in again; the
  menu disappears and nothing else changes.
- Not in this change: global menus for Qt 6.10 and newer programs. The phone session has no Window menu.
