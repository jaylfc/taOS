### Added
- Chat header (desktop, mobile, and the taOS talk pop-out) now offers "Open terminal" and "Open desktop" for an agent DM: the terminal action opens the agent TUI or its container terminal, the desktop action appears only when the agent reports a desktop session and starts it, surfacing the one-time VNC password.
- The agent shortcut launch logic moved from the Agents app into a shared desktop/src/apps/agent-actions.ts helper used by both surfaces.
- use-agent-shortcuts now skips the fetch when no agent is selected instead of requesting an empty id.
