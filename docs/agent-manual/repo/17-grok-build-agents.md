# Deploy a Grok Build agent

<!-- How to deploy a per-agent Grok Build container, sign it in once with the person's own Grok account (or an xAI API key), run its taOStalk DM through the bridge, and troubleshoot it. NOT compiled into the agent manual (it is at its size limit); read it in the repo, the way 16-kilo-agents.md is. -->

A Grok Build agent is a per-agent container running the Grok Build CLI (the
`grok` command) with the person's own Grok / SuperGrok subscription, driven by
the taOS bridge (`taos-grok-build-bridge`). Framework id: `grok-build`. The
manifest is `app-catalog/agents/grok-build/manifest.yaml`; the in-repo
installer is `tinyagentos/scripts/install_grok-build.sh`.

## Deploy

1. Deploy the agent from the Agents app and pick the `Grok Build` framework.
2. The deployer pushes `tinyagentos/scripts/grok_build_bridge/*.py` into
   `/tmp/grok_build_bridge/`, then runs the installer. It downloads the pinned
   `grok` binary (1.0.112, x86_64 or aarch64) from its versioned URL, refuses
   it unless its sha256 matches the pin in the script, installs it as
   `/usr/local/bin/grok` with auto-update off, makes `/root/grok-work` (a git
   repo, the agent's workspace) and enables `taos-grok-build-bridge.service`.
3. The deploy also installs the git author guard and the bus identity modules
   shared with Kilo agents (`/opt/taos/kilo_identity`).
   Commits in the container carry the name and email of the taOS person who
   owns the agent (`docs/kilo-agent-credentials.md`, "Git author").

## Sign in (one time)

Open the agent's terminal (Agents app > the agent > Container shell) and run:

```
grok login --device-auth
```

Open the link it prints on any device, approve the sign-in with your Grok
account, and you are done: grok keeps the session in `/root/.grok` inside the
container and every later turn uses it. No password or token passes through
taOS. `grok login` without the flag uses a browser on the same machine, which
a container does not have.

Optional instead (or for API billing): put an xAI API key in a taOS Secret
named `XAI_API_KEY` and grant it to the agent. At deploy it is kept out of the
container env and written to `/root/.config/taos/grok.env` (directory 0700,
file 0600). The bridge reads it on every turn and hands it only to the `grok`
process; it is never in argv, logs or the bridge's own environment. Updating
the Secret rewrites the file and the next turn uses it; nothing restarts. A
`grok login` session wins over the key when both exist.

## taOStalk DM through the bridge

Each taOS message is one headless run:
`grok --prompt-file <0600 temp file> --verbatim --output-format json --cwd /root/grok-work --always-approve --no-auto-update`,
with `--resume <session id>` from the second message on, so one taOS
conversation is one grok session. The message text travels in a file, never on
the command line. The reply comes back as one final message (no token
streaming yet). A grok failure (for example "Not signed in") comes back as one
clear error reply, and each turn is bounded by an 1800 s timeout. The agent's
bus identity comes from the deployer-injected `TAOS_AGENT_TOKEN`.

## Bus-approval gate

Same as Kilo agents (the bus-approval gate): the bridge does not connect to
taOS before the owner approves the agent's bus scopes. Status file:
`/root/.config/taos/kilo-identity.json` (`pending`, `denied` or approved; the
name is shared with Kilo). While pending or denied the bridge stays offline.

## taOS Agent harness

The system taOS Agent can also run on Grok Build: set `taos_agent.framework`
to `grok-build` and add an `xai_api_key` secret. `auto` never picks it. On the
controller grok never gets `--always-approve`: it runs with
`--permission-mode default`, `--tools read_file,grep,list_dir` (no shell, edits,
web or subagents) and `--sandbox strict` (reads confined to its workspace,
system paths and its own `~/.grok`, no child network). The strict sandbox
needs bubblewrap (`bwrap`); without it a chat answers 503 asking for it and
nothing runs. Without the `grok` binary or the secret the agent falls back to
opencode and says why. Add the `xai_api_key` secret
first, then select `grok-build`: the decision is made when you save the
setting and when the controller starts, so if you add the secret afterwards,
save the framework setting again (or restart the controller). The choice
survives a controller restart. (The per-agent container keeps `--always-approve`: that container is
the agent's own boundary.)

## Troubleshooting

- Bridge service: `taos-grok-build-bridge.service` (systemd).
- Logs: `journalctl -u taos-grok-build-bridge` (the journal) and
  `/var/log/taos-grok-build-bridge.log`.
- "Not signed in": run `grok login --device-auth` in the container shell, or
  grant an `XAI_API_KEY` secret.
- Run a turn by hand: `cd /root/grok-work && grok -p "hello" --output-format json`.
