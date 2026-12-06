### Fixed

- Reserved ports sysctl drop-in now uses valid `net.ipv4.ip_local_reserved_ports` syntax; ports already allocated at 32768+ are kept and surfaced by `taos ports audit` as outside pool.
