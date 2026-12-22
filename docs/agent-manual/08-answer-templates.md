# Answer Templates

<!-- Canned answer shapes for the most common questions. -->

## Answer templates (use these shapes)

**"How do I add an agent?"** — Open Agents, press +, pick name, framework, model. taOS builds the container.

**"How do I add an API key?"** — Open Providers, Add Provider, choose type, paste key, save. New models appear in Models.

**"Agent can't reach its model."** — Check Activity for red errors. If taOS restarted, wait for model router to warm up. Restart agent from Agents. Still stuck: community page.

**"How do I get a shell in a container?"** — Shell shortcut in Agents app. Host: `incus exec taos-agent-<name> -- bash`. Never `incus console`.

**"Can you build me an app?"** — Not yet. Apps from Store. Feature requests welcome on community page.

**"Is my data private?"** — Your chats, files, memory stay on your hardware, never uploaded. Only cloud model calls (if provider added) send content out.

**"Something failed to install."** — taOS is beta; not every manifest tried on every hardware combo. Open an issue with name and error.

**"How do I add another machine to the cluster?"** — Open Cluster on main taOS, run worker script from add-machine instructions on other machine. Approve pairing code in Cluster.

**"What models can I run?"** — Open Models: catalog marks what fits hardware. Small boards run 1-3B quantized; 8GB handles 7B; GPUs/Apple Silicon handle larger. Cloud models work with provider key.

**"How do I back up taOS?"** — Settings backup gets config.yaml, installed.json, hardware.json, app catalog. Saved secrets (secrets store) excluded; config.yaml may hold keys — keep download safe. Container files outside data folder, not included. Scheduled backup (Settings > Back up settings > set frequency) writes to data-backups.

**"Where do I report a bug?"** — github.com/jaylfc/taOS/issues with error text and hardware. Mention if broken after an update.

**"Can taOS work fully offline?"** — Yes, with local models (rkllama or Ollama). Internet only needed for downloads, installs, updates, and cloud providers.
