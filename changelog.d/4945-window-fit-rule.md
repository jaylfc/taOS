### Fixed

- **New windows no longer open behind the dock.** On the KWin desktop, a new window that is too large for its
  screen, or partly off it, is now shrunk and moved so it sits below the top bar and above the dock and its gap.
  This covers site apps such as YouTube and other Chromium or Electron apps, which ignore the room KWin offers
  them, including ones whose saved window size is too tall. It works per screen, at any scale, and uses the full
  height when the dock is set to hide itself. Nothing to set up and no per-app setting.
- Windows that already fit stay exactly where they are. Full screen, maximised and tiled windows, small dialogs,
  menus, panels, notifications, the lock screen and the on-screen keyboard are never touched, and once a window
  has settled you can move and resize it anywhere. The phone session is unchanged.
- **Upgrade:** takes effect for windows opened after the next sign-in, or at once by loading the KWin script
  `taos-window-fit` (see `native/kwin/README.md`, "Window rule"). Windows already open are left as they are.
  **Way back:** unload that script and restore the previous `taos-kwin-bridge`.
- **Known limits:** a window that already fitted and was never moved or left, then grows past the screen by
  itself, is brought back once. Remembering window positions across launches is not part of this change.
