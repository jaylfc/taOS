# Deploy a Kilo agent

<!-- How to deploy a per-agent Kilo CLI container, sign it in, run its taOStalk DM through the bridge, and troubleshoot it. NOT compiled into the agent manual (it is at its size limit); read it in the repo, the way mobile/15-mobile.md is. -->

A Kilo agent is a per-agent container running the Kilo CLI with its own Kilo
account, driven by the taOS SSE bridge (`taos-kilo-bridge`). The framework
manifest is `app-catalog/agents/kilo/manifest.yaml`; the in-repo installer is
`tinyagentos/scripts/install_kilo.sh` (the deployer prefers it over the generic
pip path when present).

## Deploy

1. Deploy the agent from the Agents app and pick the `kilo` framework.
2. The deployer pushes `tinyagentos/scripts/kilo_bridge/*.py` into
   `/tmp/kilo_bridge/` before running the installer, which copies them to
   `/opt/taos/kilo_bridge` and enables `taos-kilo-bridge.service`.
3. Credentials are NOT handled at deploy. Either put the account key in a taOS
   Secret named `KILO_API_KEY` and grant it to the agent (preferred; written
   0600 to `/root/.config/taos/kilo.env`, read only by `kilo-serve.service`), or
   sign in by hand below.

## Sign in

Open the agent's terminal (Agents app > the agent > terminal) and run
`kilo auth login`. Kilo keeps `auth.json` 0600 in the container. The
`kilo serve` process then runs headless on `127.0.0.1:5899` under
`kilo-serve.service`.

## taOStalk DM through the bridge

The bridge turns taOS SSE user messages into `kilo serve` turns: one kilo
session per taOS conversation, reused, streaming delta/final/tool_call/
tool_result/reasoning replies back. A kilo serve failure degrades to a clear
error reply, and each turn is bounded by a 1800 s timeout. The agent's bus
identity comes from the deployer-injected `TAOS_AGENT_TOKEN` (canonical id is
its `sub` claim).

## Bus-approval gate

The bridge must not connect to taOS before the owner approves the agent's bus
scopes (the bus-approval gate). `tinyagentos/scripts/kilo_identity/bus_gate.py`
blocks on the gate
(`wait_for_approval`) and writes its status to
`/root/.config/taos/kilo-identity.json` (`pending`, `denied`, or approved).
While pending or denied the bridge stays offline. A deployer-created agent
files one scope request on its existing identity (`a2a_send`, `a2a_receive`,
`chat_session`) and the owner approves it in taOS.

## Troubleshooting

- Bridge service: `taos-kilo-bridge.service` (systemd).
- Logs: `journalctl -u taos-kilo-bridge` and
  `/var/log/taos-kilo-bridge.log` (the unit appends there).
- `kilo-serve.service` runs the CLI; check it separately when replies stall.
- Credentials: see `docs/kilo-agent-credentials.md` for the key vs. login
  flows and the bus-identity state file.
