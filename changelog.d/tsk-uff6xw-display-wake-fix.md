### Fixed
- Desktop screenshots no longer hang when the display is in DPMS standby: the taos-kwin-bridge now wakes the display via `kscreen-doctor --dpms on` before attempting a KWin ScreenShot2 CaptureScreen, preventing spectacle from blocking/core-dumping.
