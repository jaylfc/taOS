### Added

- Chat: fork a conversation as a copy (taOS #142). `POST /api/chat/channels/{id}/fork` copies the thread up to the chosen message into a new, independent conversation; the fork records a source link. `ChatMessageStore.fork_conversation` implements the copy semantics (new message ids, source never touched).
