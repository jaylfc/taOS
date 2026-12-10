### Added
- First-run setup: the taOS Setup app (`taos-setup`) and its `/api/setup/first-run/...` routes (state, mode, join, complete) so a person or an agent can drive first-run setup; first boot leaves the controller disabled until setup decides.

### Fixed
- First-run setup is console-only: until setup completes only a loopback caller (the machine's own console) may drive `/api/setup/first-run/...`, so a device on the LAN can no longer hijack setup (for example POST join to an attacker's controller). A non-loopback caller is refused with 403; after setup the whole family answers 409.

### Changed
- First boot now starts the controller in a LOCAL setup mode (bound to 127.0.0.1 only) instead of leaving it off, so the Setup app and TUI can reach the API and nothing on the LAN can. Completing setup leaves that mode once: a controller restarts in normal mode, a join stops and disables the controller.
- The taOS session launches the Setup wizard full screen at the first graphical login while first-run is incomplete, and never after; `taos-setup` now ships with the desktop (binary, wrapper and launcher entry).
- A polish pass before the ISO ships: a branded welcome step comes first (the taOS mark, one line of what taOS is, and a single Get started button), the two choice cards carry real drawn marks instead of empty circles, the wording is plainer, one button style (primary filled accent, quiet outline) is used everywhere, after the owner approves a join the pairing instructions are hidden and a clear success state with a primary Continue appears, the step bar marks completed steps with a check, and the phone layout keeps everything above the fold.
