### Added

- A paired device can read a coding session: what you typed, what the agent
  wrote, and one line for each tool it used, back to the first message
  (`GET /api/device/v1/coding-sessions/{id}/messages`). Claude Code first; other
  tools answer that their messages cannot be shown yet.
- Commands, their arguments and output, file contents and paths are never sent.
  Text that you typed or an agent wrote can still contain a password.
- Two switches, both off until you turn them on: the new device right
  `sessions:content` (Cluster, Devices, or the pairing card), and
  `--session-text` where the collector runs on the machine. taOS cannot turn the
  second one on.
- Pages pass through the controller's memory only; nothing is stored or logged.
