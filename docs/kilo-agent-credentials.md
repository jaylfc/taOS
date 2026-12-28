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

The guard applies to Kilo and Grok Build agents. At deploy it sets the
container's system `user.name` / `user.email` to the taOS person who owns the
agent, and installs hooks in `/opt/taos/git-hooks` (system `core.hooksPath`)
that refuse a commit whose author or committer is not that person, and refuse
to push any such commit, so `--no-verify` commits cannot leave the container.
Code: `kilo_agent/owner_identity.py` (who) and `kilo_agent/git_guard.py`
(enforcement). The agent is root inside its own container, so this stops
mistakes and casual overrides, not a determined bypass; the receiving side's
author check is the backstop.

Who the owner is:

- Deploy: the account recorded as the agent's owner in the agent registry.
- `taos worker convert-to-lxc` redeploy: the same registry record, looked up in
  the controller's data directory by the `registry_canonical_id` of the agent's
  row in `agents.json`. A row without one gets the neutral identity below, never
  that of the person running the command.
- Profile import: the importing person (an import records no registry owner).
  Only Hermes can be imported today, so no guard is installed by this path.

An agent whose registry record is missing, suspended or revoked has no owner and
gets the neutral identity.

What the identity is, from the account:

| Field | Value |
|---|---|
| Name | full name; else username; else `taOS user` |
| Email | account email; else `user-<account id>@taos.invalid`; with no account, `owner@taos.invalid` |

`.invalid` is a reserved domain, so a generated address can never be anyone
else's. Values are trimmed, and spaces and `. , : ; " ' \` are dropped from
both ends because git drops them itself (`Sam Jr.` is written `Sam Jr`). A
value with a line break or other control character, `<` or `>` is not used
(the next fallback applies). An email must contain `@` and no spaces.

The identity is written once, at deploy. Changing your name or email
afterwards does not change it in containers that already exist, and taOS
controller updates do not rewrite their hooks. There is no in-place refresh: a
new identity (or the fix for an agent deployed with an older taOS) takes a new
container. Removing an agent only archives it: its container, workspace and
memory stay, and the container keeps its name. So copy out anything the new
agent needs, remove the old one, then deploy under a different name, or delete
the archived agent for good first if you want the same name.
