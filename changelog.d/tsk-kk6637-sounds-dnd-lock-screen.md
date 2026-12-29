### Fixed

- System sounds now respect Do Not Disturb and the lock screen: the bar reads the `dnd` state from the toast settings (followed live) and the lock state from KWin's org.freedesktop.ScreenSaver, failing closed, so a volume key stays silent while Do Not Disturb is on or the screen is locked unless allowed on the lock screen.
