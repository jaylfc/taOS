### Added

- Native Agents client and CLI for shortcuts, terminals and detail sections: `taosctl shortcuts list|launch <agent> [idx]` and `taosctl agents term <agent> [--shortcut N]`, a tty bridge to the agent's terminal WebSocket that applies window resizes to the PTY and survives a reconnect/reattach via the ticket-bound session. The Rust `taos-client` gains typed `shortcuts` (list, launch) and `terminals` (list, kill, restart) operations, each decoding its fixture, with matching taosqt `Shortcuts`/`Terminals` operations and fake-controller routes for client tests.
