### Fixed

- install_kilo.sh now installs python3-httpx (apt, with a pip --break-system-packages fallback) and verifies the httpx import before enabling taos-kilo-bridge.service; fresh Kilo agent bridges no longer crash-loop with ModuleNotFoundError.

### Security

- TAOS_LOCAL_TOKEN moved out of the bridge unit Environment= line into the 0600 EnvironmentFile (/root/.config/taos/bridge.env); systemctl cat no longer prints the token.
- install_kilo.sh now enforces TAOS_LOCAL_TOKEN with a :? guard before writing bridge.env, so an unset or empty token fails the install instead of silently writing an empty credential (and an existing bridge.env is never truncated).
