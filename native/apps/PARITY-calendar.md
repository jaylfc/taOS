# Parity: native Calendar

Sources of truth: the web app at `origin/dev` (`desktop/src/apps/CalendarApp.tsx`) and the controller's
calendar routes (`tinyagentos/routes/calendar.py`, `calendar_events.py`, `calendar_recurrence.py`).
Code: `native/apps/calendar/`, client `native/taos-client/src/calendar.rs`.

## The web app

The web Calendar is a month date picker; it does not read or write events.

| Web | Native | Status |
|---|---|---|
| Month grid with other-month days | Month view and the small month in the sidebar | included |
| Previous and next month | Toolbar `<` and `>` (step follows the view) | included |
| Today | Toolbar Today, key T | included |
| Select a day (spoken name per day) | Click or keys in the small month, day heads, month cells | included |
| Weekday header | All views, first day of week from the system locale | included |
| Selected-day agenda, "No events." | Sidebar list; on the phone the day list, "Nothing planned" | included |

## Controller functions

| Function | Route | Status |
|---|---|---|
| Events in a range | `GET /api/calendar/events` | included |
| Create, edit | `POST`, `PATCH /events/{id}` with `version` | included |
| Move to next week, drag, resize, new date and time | `POST /events/{id}/move` | included |
| Delete and undo | `DELETE /events/{id}`, `POST /events/{id}/restore` | included |
| One occurrence of a repeating event | `occurrence` on patch, move, delete, restore | included |
| This and later occurrences | none on the controller | missing (not offered) |
| List calendars | `GET /api/calendar/calendars` | included |
| Create a calendar | `POST /calendars` | only the first one, made when an event is saved and there is none |
| Rename, recolour, delete, restore a calendar | `PATCH`, `DELETE /calendars/{id}`, restore | missing |
| Changes feed | `GET /api/calendar/changes` | missing: live events say something changed and the range is read again |
| `If-Match` | header | not used: the `version` field does the same check |
| Edit `exdates`, set `ical_uid` | event fields | missing |
| Attendee reply status | `attendees[].status` | kept, not shown or changed |
| Rules beyond daily, weekly, monthly, yearly | `rrule` | shown and kept as "Custom", not edited |

## Left out on purpose

- **Email attendees** (in the design pictures): there is no native mail app that could take it, so there is
  no button.
- **The "after an agent reschedule" card** and the texts of the pictures are examples, not features. Agents
  are refused by the calendar routes.
- Calendar colours are the nearest theme colour to the stored one, so every theme stays readable.
- Which calendars are hidden is remembered on this computer only.

## The agent path

Every action is one client operation (`calendar.*` in `native/taos-client-ffi`), so a program signed in as a
person can do the same. The controller refuses agent tokens on these routes.
