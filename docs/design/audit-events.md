# taOS shared audit-event schema

This is the ONE event schema taOS event sources write to. The task-history
events in `tinyagentos/projects/task_store.py` are the reference implementation;
other sources (OS events, agent actions, decisions) reuse the same shape so a
single search surface can answer "who did what, where, when, and how" across
the whole system.

## Fields

Every event carries these fields. The task-history store writes them as columns
on `task_events`; a future shared table or bus frame keeps the same names.

| Field | Meaning |
|---|---|
| `id` | event id (`evt-...`) |
| `task_id` / `element_id` | the card and, when nested, the board element |
| `project_id`, `project_name`, `project_slug` | the project, denormalised at write time |
| `task_title` | the card title at write time |
| `actor_id`, `actor_handle`, `actor_kind` | who acted: system id, registry handle (agents), and `human` / `agent` |
| `action` | what happened (`task.created`, `task.updated`, `comment.added`, ...) |
| `field` | the field the action touched, when field-scoped |
| `before`, `after` | the values around the change (JSON) |
| `context` | the caller bundle: `via` (auth path), `origin_host`, `trace_id`, optional `reason` and `agent_name` |
| `ts` | write time (epoch seconds) |

## Denormalisation rule

Context that can change later (project name, card title, actor handle) is
written ONTO the event at the moment it is recorded, not joined at read time.
A renamed project's old events keep the name they had when they were written;
a moved card keeps its old title. This is why `project_name`, `project_slug`,
`task_title` and `actor_handle` are columns on the event row rather than
lookups. Existing databases upgrade in place: the columns are added by
`_post_init` and pre-fix rows keep `NULL` context, which is correct (the
context was never captured for them).

## Search

`GET /api/history/search` (routes/projects.py) is the search surface over these
events. Filters AND together: `project_id`, `task_id`, `actor_id`, `action`,
`field`, a `ts_from` / `ts_to` window, and `q` free text matched against the
denormalised project name/slug, card title, actor handle, and the
before/after/context payloads. An owner or admin searches across all projects;
a plain member is scoped to the projects they own or belong to
(`ProjectStore.list_project_ids_for_member`), so the search never leaks another
project's history.

## taOSmd mirror

Every task-history event is mirrored to the taOSmd memory archive
(best-effort, after commit, never blocking the mutation) carrying the same
denormalised fields, so memory search finds who did what on which project.