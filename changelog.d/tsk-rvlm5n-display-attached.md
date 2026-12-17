### Added

- **KWin session: display wake and sleep leave the screens alone while a remote attach holds the display** -- `session/taos-display-attached` reports whether $XDG_RUNTIME_DIR/taos/display-attached is held by a live pid (exit 0 / 1; `-v` prints the replaced output), and `session/taos-display-wake` skips powering the outputs off and on and logs the skip to the journal when a remote attach owns them, so an attach never fights display sleep and wake.
