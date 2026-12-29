### Added

- **The engine of the native Files app (native desktop, tsk-vywzks).** This is groundwork: there is no window yet,
  nothing is installed and nothing on your screen changes. It will let one Files app, on desktop and phone, show
  your devices, your places (Home, Pictures, Documents, Downloads), what is shared and your bins, and browse this
  computer even when the controller is off. Other devices read "Not connected yet" and are never shown as empty.
- On this computer the engine can list and watch a folder, make a folder, rename, copy and move to the bin. It never
  writes over an existing file, shows links as links and marks dot names as hidden.
- Known limits: other devices' files, what is inside a bin, restoring, and progress for a long copy are still
  planned. There is no command or API for agents for this engine yet; the controller's file routes are unchanged.
- No upgrade step, no restart, no setting.

### Changed

- The Projects app's file list shares its row building with the new engine; it looks and behaves as before.
