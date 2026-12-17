### Added
- **Grok Build agents** (framework `grok-build`, shown as "Grok Build"). You can now deploy an agent that runs the Grok Build CLI (the `grok` command) in its own container and talks to you in taOStalk like any other agent.
  - **Where:** Agents app > Deploy > pick **Grok Build**. Catalog entry `app-catalog/agents/grok-build/manifest.yaml`, with its own theme-coloured icon.
  - **Sign in once with your own Grok / SuperGrok subscription:** open the agent's **Container shell** and run `grok login --device-auth`, open the link it prints on any device, and approve. No password or token passes through taOS. Or grant a taOS Secret named `XAI_API_KEY` (an xAI API key) to the agent instead. That key is kept out of the container's environment and stored 0600 in `/root/.config/taos/grok.env`. Updating the Secret takes effect on the next message, with no restart. A `grok login` session wins over the key when both exist.
  - **How it works:** every message you send is one headless `grok` run in the agent's workspace (`/root/grok-work`). Each taOS conversation keeps its own grok session (`--resume`), so context carries across messages. Your message travels in a private file, never on a command line. Errors such as "Not signed in" come back as one clear reply, and a turn stops after 30 minutes.
  - **Pinned and checked:** the installer (`tinyagentos/scripts/install_grok-build.sh`) downloads grok 1.0.112 for x86_64 or aarch64 from its versioned URL and refuses to install it unless its sha256 matches the value pinned in the script. Upstream publishes no checksum file, so taOS pins its own. grok's self-update is turned off for the bridge and for the container shell.
  - **Same safety rails as Kilo agents:** the git author guard and the bus-approval gate both apply, so the agent stays offline until you approve its bus scopes. It is also listed in the adapter registry and the framework list.
  - **Agent / API path:** deploy through the same deploy API as any framework with `framework: "grok-build"`. Rotate the key with `PUT /api/secrets/XAI_API_KEY`; the response lists the rotated agents under `grok_build_rotation`.
- **Grok Build as the taOS Agent harness** (operator override only, never picked by `auto`): set `taos_agent.framework` to `grok-build` and add an `xai_api_key` secret. Without the `grok` binary or that secret, the taOS Agent falls back to opencode and says why. The shared taOS Agent model setting is passed to grok only when it names a grok model (`grok-...`); otherwise your account's default model is used.
- Docs: `docs/agent-manual/repo/17-grok-build-agents.md` covers deploy, the one-time login, the optional key, the bridge, the bus-approval gate and troubleshooting (`journalctl -u taos-grok-build-bridge`).

### Changed
- Internal: the Kilo API key writer is now shared (`write_env_file`), and the Kilo / Grok Build deploy hooks go through one module (`tinyagentos/cli_agent_provision.py`). Kilo agents behave exactly as before.

### Known limitations
- Replies arrive whole, not streamed token by token, and tool calls are not shown as separate steps yet. The JSON output mode returns one object per turn; grok's streaming output modes are a planned follow-up.
- Attachments are not passed to Grok Build yet.
- The bus status file keeps the shared name `kilo-identity.json`.
- Only Linux x86_64 and aarch64 containers are supported, the platforms the pinned checksums cover.

### Upgrade and rollback
- Nothing to do for existing agents. To remove a Grok Build agent, delete it like any other agent. To stop using the harness, set `taos_agent.framework` back to `auto`.
