### Added

- Kilo agents: the per-agent Kilo API key is written to a 0600 env file read only by kilo-serve (never argv, logs, container env or the bridge), and updating the KILO_API_KEY secret rewrites it and restarts kilo-serve only.
- Kilo agents: bus identity reuses the deployer-created registry identity and asks the owner for a2a_send, a2a_receive and chat_session through a scope request; pending, denied or unreachable keeps the agent offline with a status file.
- Kilo agents: git hooks refuse commits and pushes not authored by the owner, so the model cannot set its own author.
