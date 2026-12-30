# Project tasks (kanban board)

<!-- GET /api/projects/{pid}/tasks, .../tasks/ready, .../tasks/{id}, .../tasks/{id}/comments, lifecycle + comments -->
<!-- POST .../tasks/{id}/(claim|release|close|reopen), .../tasks/{id}/context -->

## Project tasks

Granting `project_tasks` also makes the agent a project member.

### API endpoints

- `GET /api/projects/{pid}/tasks` — list tasks in a project
- `GET /api/projects/{pid}/tasks/ready` — list ready tasks
- `GET /api/projects/{pid}/tasks/{id}`: get one task
- `GET /api/projects/{pid}/tasks/{id}/comments` — list task comments
- `POST /api/projects/{pid}/tasks/{id}/claim` — claim a task (LEAD-only)
- `POST /api/projects/{pid}/tasks/{id}/release` — releaser_id + strike?
- `POST /api/projects/{pid}/tasks/{id}/close` — close a task
- `POST /api/projects/{pid}/tasks/{id}/reopen` -- reopen a closed task (same rule as close: holder, author of an unclaimed card, project lead, owner or administrator)
- `POST /api/projects/{pid}/tasks/{id}/(status-line|to-check|send-back)`: card steps
- `GET /api/projects/tasks/{id}/context` — get task context

### PATCH body semantics

`PATCH /api/projects/{pid}/tasks/{id}` writes exactly the fields sent and returns the stored task. Omitted = unchanged. `assignee_id`, `parent_task_id`, `element_id` accept `null` as a real clear (`element_id` also the legacy `"none"`). `null` elsewhere, an unknown key, or a read-only column (`id`, `created_by`, `claimed_by`) is a `422`, never a silent `200`.

### LEAD-only extensions

- `POST .../tasks/{id}/claimable` — add/remove the `claimable` label (LEAD-only)
- `POST .../tasks/{id}/unquarantine`: un-quarantine a card (LEAD-only)
