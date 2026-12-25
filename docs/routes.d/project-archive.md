# Project archive / unarchive

## POST /api/projects/{project_id}/unarchive

Same gate as `archive`: the project owner or any administrator may unarchive.
Other identities receive `404 not found`.

### Successful response (200)

Returns the project with `status` set to `active`, `archived_at` cleared,
and records `project.unarchived` in the activity log.

### Error responses

- **409**: project is not archived (e.g. already active or deleted).
- **404**: project not found, or the caller is not the owner nor an administrator.

### Activity logged

`project.unarchived`
