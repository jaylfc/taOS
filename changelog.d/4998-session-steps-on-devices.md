### Added

- A tap on a step of a coding session can show its command and output on a
  paired device (`GET /api/device/v1/coding-sessions/{id}/step`). Only for the
  step you tap, never in the pages themselves.
- A right of its own for it, "See full commands and their output" (Cluster,
  Devices), off for every device. It counts only together with "Read what is
  written in your coding sessions".
- A switch of its own on the machine, `--session-steps`, off until you turn it
  on: commands and output often contain passwords, and nothing is removed.
