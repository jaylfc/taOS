### Added
- New folder: Ctrl+Shift+N creates a new folder; validates name (not empty, not '/', not '.' or '..'); checks listing for existing name; refusal shown in controller's words
- Move to trash: Delete key confirms first; item moves to project's unified trash; no permanent delete; says "Move to trash", not "Delete for good"
- Context menu: right-click, menu key, and long press on file rows opens menu with Open, New folder, Copy path, Move to trash; menu takes extra entries from list property for other cards
- Keys: Ctrl+Shift+N for new folder, Delete asks confirmation, F5 refreshes listing
- Agent paths: POST /api/projects/{slug}/mkdir for new folder, DELETE /api/projects/{slug}/files/{path} for move to trash
- Phone: menu appears as bottom sheet; one-column layout; touch targets at least 44 px; no sideways scroll
- Known limits: download card entries added via entries property; refusal messages use plain words, not raw JSON
