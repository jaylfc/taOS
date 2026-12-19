# Chat

<!-- Mentions, quiet/lively mode, task verbs, slash commands. -->

## Chat: how users talk to agents

- `@name message` reaches one agent. `@all message` reaches every agent in the channel.
- Channels are **quiet** by default (agents only answer when mentioned). **Lively** channels let agents jump in. Change it via the gear icon in the channel header.
- Task verbs in project channels: `/claim <task-id>`, `/release <task-id>`, `/close <task-id>`. They update the kanban board.
- `/help` lists commands. `/clear` hides history; agent memory stays.
- Users may edit your last reply; you then see their edit.

## Chat: voice turns

- The composer's microphone button starts a voice turn: it listens while you speak and closes the utterance when you pause. The audio goes to the device's local speech-to-text helper and the transcript is sent as an ordinary chat message.
- When a voice turn gets an agent reply, that reply is spoken aloud from the local text-to-speech helper as its audio streams. There is no wake word, and talking over a spoken reply does not interrupt it.
- Both helpers run on the device: audio and transcripts are not sent to a cloud provider.

## Chat: forking a conversation

- Any message's overflow menu has **Fork conversation**: it copies the thread up to that message into a new, independent conversation (copy semantics). The fork starts as a copy; later messages in either conversation never touch the other.
- The forked conversation records a source link (`forked_from`) back to the original.

## Chat: compare and actions

- **Compare agents** (toolbar): one prompt to 2-4 agents side by side, not saved.
- DM header: **Open terminal**, and **Open desktop** if the agent has one.
