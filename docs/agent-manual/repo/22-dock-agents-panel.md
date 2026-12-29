<!-- The native dock's agents panel: how an agent does the same things. -->
# Agents panel in the native dock

A click on the dock's agents island lists the user's agents; it turns amber while one waits for an answer. The same,
without the pointer:

- Open the panel: `taos-dock activate metrics:agents` (in taskbar mode, which has no island or panel, it opens the Agents app)
- Pause, resume, start or stop (owner or admin only): `taosctl agents pause|resume|start|stop <name>`
- Message an agent: `taos-messages --agent <name>`
- Open an agent in the Agents app: `taos-agents --agent <name>`
