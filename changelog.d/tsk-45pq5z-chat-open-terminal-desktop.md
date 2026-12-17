### Added
- Chat header (desktop, mobile, and the taOS talk pop-out) now offers "Open terminal" and "Open desktop" for an agent DM: the terminal action opens the agent TUI or its container terminal, the desktop action appears only when the agent reports a desktop session and starts it, surfacing the one-time VNC password.
- The agent shortcut launch logic moved from the Agents app into a shared desktop/src/apps/agent-actions.ts helper used by both surfaces.
- use-agent-shortcuts now skips the fetch when no agent is selected instead of requesting an empty id.

### Fixed: agent actions on desktop + standalone chat (tsk-45pq5z, PR 4759)
- MobileSplitView's desktop branch now renders detailActions above the detail pane; previously they were mobile-nav-only, so MessagesApp's Open terminal / Open desktop header actions never appeared on desktop.
- The standalone chat PWA (chat-main) marks the document on mount; agent shortcut launches from that surface deep-link to the desktop shell (/desktop?app=...) instead of opening a window no window host would render. The full shell is unaffected.
- Tests: red-first vitest coverage for both (MobileSplitView.desktop.test.tsx; AgentActions.test.tsx standalone + full-shell guards).
