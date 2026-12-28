### Added

- A paired device can read a coding session: what you typed, what the agent
  wrote, and one line for each tool it used, back to the first message
  (`GET /api/device/v1/coding-sessions/{id}/messages`). Claude Code first, Antigravity
  later; other tools answer that their messages cannot be shown yet.
- The arguments of a tool call, its output and the contents of files are not
  sent. What you typed, what an agent wrote and the short description it gave a
  tool call are sent as they are, and can contain a path, a command or a password.
- Two switches, both off until you turn them on: the new device right
  `sessions:content` (Cluster, Devices, or the pairing card), and
  `--session-text` where the collector runs on the machine. taOS cannot turn the
  second one on for a machine that you joined. Containers need it too.
- The switch for the new right says that session text can include passwords.
- Pages pass through the controller's memory only; nothing is stored or logged.
