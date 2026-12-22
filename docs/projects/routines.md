# Project routines (web)

Project routines create tasks on a project schedule or trigger.

## What you can do

- Create a routine with a title, task body, assignee, and trigger.
- Choose a schedule trigger (cron), a webhook trigger, or manual/API only.
- For cron routines, pick a preset or set a weekly day and time.
- Edit an existing routine. The form opens with the current values and saves only the fields you changed.
- Enable or disable a routine.
- Run a routine now.
- Delete a routine after confirmation.

## Schedule notes

- Cron schedules are interpreted in UTC. The UI shows the schedule in words with UTC.
- The next run is also shown in your local time.
- The trigger type cannot be changed after a routine is created. To use a different trigger, create a new routine.

## API

- `GET /api/projects/{project_id}/routines`
- `POST /api/projects/{project_id}/routines`
- `PATCH /api/projects/{project_id}/routines/{routine_id}` (only changed fields)
- `DELETE /api/projects/{project_id}/routines/{routine_id}`
- `POST /api/projects/{project_id}/routines/{routine_id}/trigger`
