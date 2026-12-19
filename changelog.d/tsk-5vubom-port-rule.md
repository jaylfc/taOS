### Added

- Port pool narrowed to 30000-32767 below the Linux ephemeral range (32768-60999); installer and controller write sysctl.d drop-in for `net.ipv4.ip_local_reserved_ports` (idempotent, merged with existing values); persistent port registry (app/service id -> port, owner, purpose, created) in controller DB with existing-DB migration; popular defaults 1234, 7777, 9222, 11434 added to RESERVED_PORTS; `taos ports list|audit` CLI and admin route audit listening sockets on reserved/popular default ports with owner and suggested pool port; docs page on the port rule.
