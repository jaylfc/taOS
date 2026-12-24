### Added

- New folder: `Ctrl+Shift+N` creates a new folder in the current project's files. Validates the name (must not be empty, must not start with `/` or be `.` or `..`). Checks the listing for the name first, because the route answers OK for a folder that already exists. A refusal is shown in the controller's words if the name is invalid or already exists.
- Delete/move to trash: `Delete` key moves the selected item to the project's trash after confirmation. There is no permanent delete within the UI - items are moved to the unified Trash (tsk-6446tp). Say "Move to trash", not "Delete for good".
- Context menu (right click, menu key, long press): Open, New folder, Copy path, Move to trash. The menu takes extra entries from a list property so that the download card adds its own. On desktop: popup menu beside the selection. On phone: bottom sheet.
- Refresh: `F5` reloads the current folder listing.
- Keys: `Ctrl+Shift+N` new folder, `Delete` asks confirmation, `F5` refresh.

Agent paths:
- POST /api/projects/{slug}/mkdir - Create a new folder
- DELETE /api/projects/{slug}/files/{path} - Move a file or directory to the project's trash

Phone differences:
- One column layout, detail opens as a bottom sheet with Back button
- Touch targets at least 44 px
- Menu opens as bottom sheet on phone instead of popup on desktop

Known limits:
- Rules follow the project tab folder pattern (native/README.md, Projects tabs section)
- No permanent delete within the UI