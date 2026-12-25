### Added

- The live list says what a working Claude Code or Antigravity session does right now and since
  when: command, edit, read, web, helper, tool or thinking (`activity`,
  `activity_since`). It is one word of a fixed list, checked on the controller
  too, and `sessions:read` is enough for it. The collector takes it from the last
  step in the session's file; the step's title, command and paths stay on the
  machine. `--no-activity` switches it off there.
