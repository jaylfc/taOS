### Added
- The taOS-Kilo bridge now passes the bus-approval gate before connecting: it files one scope request (a2a_send, a2a_receive, chat_session) on the agent's existing registry identity and stays offline until the owner approves, while writing a status file (kilo-identity.json) the Agents app and the bridge journal can surface.
- install_kilo.sh hands the agent's registry identity to the bridge unit through a 0600 bridge.env read via EnvironmentFile, so the token is never baked into the unit file and never echoed.
