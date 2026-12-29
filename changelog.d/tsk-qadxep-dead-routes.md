### Fixed

- **Fixed four frontend calls to nonexistent backend routes (`tsk-qadxep`).**
  - `ProjectTaskList` now calls `GET /auth/me` (instead of `/api/auth/me`) and reads `user.id`.
  - `NotesApp` entry revision lookup now calls `GET /api/notes/{doc_id}/entries/{entry_id}/at/{rev_index}` (instead of `.../history/at/...`).
  - `NotesApp` member removal now calls `DELETE /api/notes/{doc_id}/members/{member_type}/{member_id}` (passing `member_type` from the member record).
  - `FilesApp` no longer offers Open/Download or image thumbnails for shared-folder files (where no per-file read route exists), avoiding requests to `/api/shared-folders/{name}/files/{path}`.
