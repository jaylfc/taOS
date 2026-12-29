### Added

- **Live pictures in the dock's window previews (native desktop).** The cards that open over a running app now show
  what is in each window, refreshed every two seconds while the panel is open, instead of only the app's icon.
- No setting and nothing to do on upgrade. Settings > Dock still turns the previews off.

### Security and privacy

- The dock may now read the screen: KWin is told to answer `taos-dock`'s requests for window pictures. The dock asks
  only while the preview panel is open, keeps the pictures in memory only, never asks while the screen is locked or the
  lock state is unknown, and never shows a window that forbids capture. These limits are kept by the dock; KWin's
  permission itself cannot express them.
- On Debian 13's KWin (6.3.6) no window can ask not to be captured, so that last limit does nothing there yet.

### Fixed

- Locking the screen now stops the pictures (and closes anything else that must not stay over a lock screen) as soon
  as the lock begins, not about a second later when it stands.
- A window that closed, or began to forbid capture, while its picture was still on the way no longer has that picture
  kept.
