### Fixed
- Messages app now auto-updates when chats are created, renamed, archived, restored, deleted, or when members change, using the OS event stream (chat.channels.changed). Agent list updates live on agents.status.changed. Reconnecting the chat WebSocket refetches messages to fill any gap without duplicates.
