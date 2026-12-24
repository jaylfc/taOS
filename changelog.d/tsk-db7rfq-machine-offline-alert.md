### Changed

- When a cluster machine stops sending heartbeats, the alert is now titled `<name> went offline` and says when it was last seen (UTC) and which of its backends or capabilities are not available until it is back. When the machine registers again, the back online alert starts with how many minutes it was offline, when that time is known.
