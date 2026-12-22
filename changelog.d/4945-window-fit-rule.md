### Fixed

- **New windows no longer open behind the dock.** On the KWin desktop, a new window that is too large for its
  screen, or partly off it, is now shrunk and moved so it sits below the top bar and above the dock and its gap.
  This covers site apps such as YouTube and other Chromium or Electron apps, which ignore the room KWin offers
  them, including ones whose saved window size is too tall. It works per screen, at any scale, and uses the full
  height when the dock is set to hide itself. Nothing to set up and no per-app setting.
- Windows that already fit stay exactly where they are. Full screen, maximised and tiled windows, small dialogs,
  menus, panels, notifications, the lock screen and the on-screen keyboard are never touched, and once a window
  has settled you can move and resize it anywhere. The phone session is unchanged.
- **Upgrade:** takes effect for windows opened after the next sign-in. On a desktop that is running now,
  `sudo native/kwin/install-window-fit.sh` applies it without signing out. Windows already open are left as they are.
  **Way back:** `sudo native/kwin/install-window-fit.sh back`, also without signing out.
- Restarting the window bridge loads the window list first and the window rule after it, and checks that the window
  list answers. A missing or broken rule cannot stop the dock's window list or the taOS keys.
- **Known limits:** a window that already fitted and was never moved or left, then grows past the screen by
  itself, is brought back once. Remembering window positions across launches is not part of this change.
