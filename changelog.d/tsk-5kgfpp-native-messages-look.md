### Added
- New Messages app look: native sidebar with sections "Agents", "Groups", "People" replacing old "Agents-DMs" and "Direct Messages"
- New message bubble design: avatars at run head, own messages right in accent colour, name and time shown once per run, capped at 560 px (desktop) / 290 px (phone)
- New header facts: "model on machine" and "Session" chip when available, search and more menu buttons
- New composer: fully round text field, grows to 6 lines, file button left, round send button right, no focus steal on phone open
- New running line over text field: "Running a command, 33 s" from live session, hidden when unknown
- New message button "New message" in side column and empty state, opens chat composer
- Engine support for channel topic display and live session state

### Fixed
- Sidebar section names now show as plain words "Agents", "Groups", "People" instead of enum values
- Empty state now shows "Pick a conversation" detail text and "New message" button
- Session chip now displays "Session" instead of "paused"
- Model on machine now displays from channel topic field
- File attachment button "Add a file" added to composer
- Composer no longer steals focus when opening on phone
