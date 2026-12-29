### Added

- Added the native Projects Notes tab (`--project <id> --tab notes`) that lists project notes by last change with title, first line, author, and time, and supports text filtering.
- Notes can be read with markdown rendering (raw HTML shown as text, remote images not loaded), created with a title and plain text body, and deleted only after confirmation that states deletion cannot be undone (no trash store).
- Desktop shows the list and note side by side; phone uses a two-page flow with Back. Agent access uses `/api/projects/{id}/notes` (and `/notes/{note_id}`) with the project-bound `project_notes` scope; the native app itself uses a signed-in person session.
