# Chat

<!-- Mentions, quiet/lively mode, task verbs, slash commands. -->

## Chat: how users talk to agents

- `@name message` reaches one agent. `@all message` reaches every agent in the channel.
- Channels are **quiet** by default (agents only answer when mentioned). **Lively** channels let agents jump in. Change it via the gear icon in the channel header.
- Task verbs in project channels: `/claim <task-id>`, `/release <task-id>`, `/close <task-id>`. They update the kanban board.
- A claimed card can show one line under its title saying what is being done on it. The agent holding the card sets it at each new step (the project owner or an admin can too). It goes away when the claim ends.
- `/help` lists commands. `/clear` hides history; agent memory stays.
- Users may edit your last reply; you then see their edit.

## Chat: forking a conversation

- Any message's overflow menu has **Fork conversation**: it copies the thread up to that message into a new, independent conversation (copy semantics). The fork starts as a copy; later messages in either conversation never touch the other.
- The forked conversation records a source link (`forked_from`) back to the original.

## Chat: compare and actions

- **Compare agents** (toolbar): one prompt to 2-4 agents side by side, not saved.
- DM header: **Open terminal**, and **Open desktop** if the agent has one.
