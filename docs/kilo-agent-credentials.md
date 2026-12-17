# Kilo agent credentials and bus identity

How a per-agent Kilo CLI container (framework `kilo`) gets its credentials and
its place on the bus. Code: `tinyagentos/kilo_agent/` (controller side) and
`tinyagentos/scripts/kilo_identity/` (container side, standard library only).

## Kilo API key

Preferred: put the account's key in a taOS Secret named `KILO_API_KEY` and
grant it to the agent. At deploy the key is taken out of the container env and
written to `/root/.config/taos/kilo.env` (directory 0700, file 0600, root),
which only the `kilo-serve` unit reads (`EnvironmentFile=`). It is never in
argv, logs, the container env or the bridge env. Updating the Secret rewrites
the file and restarts `kilo-serve.service` only; the bridge keeps running.

Fallback: open the agent's Container shell and run `kilo auth login`. Kilo
keeps `auth.json` 0600 in the container.

## Bus identity

A deployer-created agent already has a registry identity (canonical id, token
in `TAOS_AGENT_TOKEN`, local token for taOStalk). That is enough to chat but
carries no bus scopes. The consent loop for external agents
(`/api/agents/auth-requests`) would mint a second identity, so it is not used.
Instead the agent files one scope request on its existing identity
(`a2a_send`, `a2a_receive`, `chat_session`) and the owner approves it in taOS.

The container-side gate (`kilo_identity.bus_gate.BusGate.wait_for_approval`)
must run before the bridge connects. It writes
`/root/.config/taos/kilo-identity.json` with `state` (`pending`, `denied`,
`approved`, `unreachable`, `no_credentials`), a human `message` and `online`.
Only `approved` lets the agent online. The token is stored 0600
(`bus.token`) and never logged.

## Git author

`/opt/taos/git-hooks` (system `core.hooksPath`) refuses a commit whose author
is not the owner and refuses to push any commit not authored by the owner, so
`--no-verify` commits cannot leave the container. The agent is root inside its
own container, so this stops mistakes and casual overrides, not a determined
bypass; the receiving side's author check is the backstop.
