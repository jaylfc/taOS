# Parity: native Routines

Source of truth: `origin/dev`, `desktop/src/apps/TasksApp.tsx` for the web app and
`tinyagentos/routes/tasks.py`, `scheduler/task_scheduler.py`, `scheduler/task_runner.py`,
`auth_context.py` for the controller. Code: `native/apps/routines/`, client
`native/taos-client/src/routines.rs`.

## What the controller really does

These shape the app; none of them is visible in the web app.

- Every `/api/tasks` route is admin only, the reads too. A member is refused; there is no read only view.
- A schedule is five field cron read as **UTC**. The app shows times in this computer's time zone.
  Summer time moves them by the hour the zone moves.
- The controller runs **only the commands it has built in**. Any other command is stored, comes due,
  has `last_run` moved on and does nothing. It does not say which commands it knows.
- `agent_name` is stored and not used when a routine comes due.
- No result, run history, running state or run-now route exists.
- `next_run` is written only when a routine comes due: empty for a new one, out of date after its
  schedule is changed. The app works the next time out from the schedule instead.
- A schedule is not checked when it is saved; a broken one is silently skipped.

## Feature by feature

Status: **done**, **different** (on purpose), **not built** (why).

| Web | Route | Status | Where in the native app, and why |
|---|---|---|---|
| Title and count "n scheduled" | | done | Side column: title; the groups carry the rows. |
| List of routines | `GET /api/tasks` | different | Two groups, Next (soonest first) and Switched off. |
| "Running now" group (the card asks for it) | none | not built | No route says what is running. |
| Row: name, agent | | done | The agent by its display name (`GET /api/agents`). |
| Row: cron text | | different | In words ("Every weekday at 09:00"). The cron text is on the page. |
| Row: command | | different | On the page, with the instructions. |
| Row: last run | | different | "Last due", because nothing says it ran. On the row of a switched off routine, and on every page. |
| Row: next run | `next_run` | different | Worked out from the schedule (see above). |
| Last result, last runs | none | not built | The controller keeps neither. |
| Run now | none | not built | No route. |
| On / off button | `POST .../toggle` | different | A switch that sets the state (`PUT {enabled}`). Toggle flips, so a repeat would undo it. |
| Edit | `PUT /api/tasks/{id}` | different | Name, schedule, command, description. The agent is shown, not offered: the route has no agent field, and the web app's change of agent is silently dropped. |
| Delete, `window.confirm` | `DELETE /api/tasks/{id}` | done | A sheet that names the routine. |
| Add: name, agent (optional), schedule (cron), command, description | `POST /api/tasks` | done | New routine sheet. |
| Add: schedule | | different | A picker in words (every few minutes, hourly, daily, weekdays, weekly, monthly) with an exact cron field beside it. Checked before it is sent. |
| Add disabled until name, schedule, command | | done | The button says which is missing by staying off. |
| "Saving..." | | done | |
| Save errors | | different | Our own words. The server's text is never shown. |
| Toggle, delete, apply errors (`window.alert`) | | different | A card on the page or in the sheet. |
| Quick start presets (empty list) | `GET /api/tasks/presets` | done | New routine sheet, and the empty list offers it. |
| Presets under the list | | different | In the New routine sheet. |
| Six built in fallback presets | none | not built | They are sample data the controller does not have. |
| Preset without id prefills the form | | different | A preset with one routine can also be copied into the form. |
| Apply a preset (`window.prompt` for the agent) | `POST .../presets/{id}/apply` | done | An agent picker and the list of what it will add. Says when those names exist already, because applying twice makes them twice. |
| "Loading routines..." | | different | Rows shaped like the list. |
| "No scheduled routines" | | done | With what to do next. |
| Keeps the list on a failed refresh | | done | And says it may be old, with Try again. |
| Refresh on window focus | | done | At most every 30 s. Also F5 and Ctrl+R. |
| Presets refresh failure | | different | Said in the sheet, with Try again. |
| Signed out | | done | The shared sign in form. |

## The same operations for agents

Every change in the window is one engine call and one client operation.

| Window | Engine (`RoutinesEngine`) | Client operation |
|---|---|---|
| The list | `refresh()` | `routines.list`, `agents.list` |
| The presets | `loadPresets()` | `routines.presets` |
| New routine | `create({name, schedule, command, agent, description})` | `routines.create` |
| Save changes | `update(id, {name, schedule, command, description})` | `routines.update` |
| Switch | `setEnabled(id, on)` | `routines.update` |
| Delete | `remove(id)` | `routines.delete` |
| Add a preset | `applyPreset(id, agent)` | `routines.apply_preset` |

Deep links: `taos-routines --item <id>` opens one, `--page new`, `--page preset:<id>`, `--page edit`
and `--page delete` (both with `--item`).
