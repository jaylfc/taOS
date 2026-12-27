### Added

- A small power menu for the phone (`taos-power-menu`): Restart, Power off and Cancel.
  - Restart and Power off ask once more: the second tap within 5 seconds does it.
  - It never opens while the screen is locked, and it closes when the lock comes.
  - It is not started by any session yet.
- The native shell can be built without the screensaver program (`-DTAOS_BUILD_SCENE=OFF`), for the phone's bundle.
