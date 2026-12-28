### Fixed

- Unpairing a device, on the device or under Cluster, Devices, now removes it
  completely: its key, push token, name, rights and the pairing request that
  made it. What earlier releases left behind for removed devices is deleted at
  the next start.
- Every open taOS page shows a paired, removed or changed device at once.
- You can unpair and pair the same device again as often as you like; approved
  pairings no longer count against the limit of starts per address. From
  outside your network over IPv6 they still count, because the whole /64
  shares one limit of three starts in ten minutes.
