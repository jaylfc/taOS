# Facts

<!-- Ports, frameworks, URLs, and install command. Quote these exactly in answers. -->

## Facts table (quote these exactly)

| Thing | Fact |
|---|---|
| Desktop URL | `http://<host>:6969` (or `http://taos.local:6969` with mDNS) |
| Controller port | 6969 |
| Browser proxy port | 6970 |
| Device TLS port | 6974 (`TAOS_DEVICE_TLS_PORT`) |
| Agents a paired device lists | deployed ones, plus your outside agents that posted on the agent bus in the last 7 days (at most 64) |
| qmd model service | port 7832 |
| rkllama (NPU models) | port 7833 on new installs; 8080 on installs from before June 2026 |
| Model routing | LLM gateway (in-process) `127.0.0.1:4000/v1` chat+embeddings; host listener 7838 |
| Agent frameworks | Hermes (default), OpenClaw, SmolAgents, Langroid, PocketFlow, OpenAI Agents SDK, Kilo |
| Memory system | taOSmd, long-term memory shared by all agents |
| Install command | `curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh \| sudo bash` |
| Community | github.com/jaylfc/taOS/discussions |
| Bug reports | github.com/jaylfc/taOS/issues |

Old installs keep their old ports automatically. Users never need to change ports by hand.
