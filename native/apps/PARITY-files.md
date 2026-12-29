# Parity: native Files

Source of truth: `origin/dev`, `desktop/src/apps/FilesApp.tsx` for the web app. Code: `native/apps/files/`, shared
parts `native/apps/common/files/`. **Only the engine exists**: no row below is on screen yet.

Status: **engine** (ready for a page), **different** (on purpose), **not built**.

| Web | Route | Status | Note |
|---|---|---|---|
| My Workspace | `GET /api/workspace/files`, watch, stats | engine | Listed under the controller. |
| Photos | `GET /api/files/locations`, `/api/photos/files` | engine | Called Pictures. No watch route. |
| Shared folders | `GET /api/shared-folders`, `/{name}/files` | engine | List only. No route reads a file or watches. |
| Agent workspaces, project files | their `files` routes | engine | |
| New folder | `.../mkdir` | engine | |
| Rename, copy | `/api/workspace/rename`, `/copy` | engine | My Workspace and this computer only; no other route exists. |
| Delete to trash | `DELETE .../files/{path}` | engine | |
| Recycle bin: list, restore, empty | `.../trash`, `/api/agents/{name}/recycle` | not built | The bins are named in the list, nothing opens. |
| Upload, drag in, download, open | | not built | Shared upload parts exist; the page brings them. |
| Grid, thumbnails, review stamps | | not built | Own cards. |
| | | different | Your devices with their state; this computer's own files; Home, Pictures, Documents, Downloads. |
| | | not built | Other devices' files ("Not connected yet"), Recent, free space. |
