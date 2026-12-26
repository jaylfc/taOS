### Fixed
- Calendar: `PATCH /api/calendar/calendars/{id}` answers 404 when the calendar is deleted between the check and the update; `shift_days` on event move is bounded to -36500..36500; event start/end on create and update must be finite, within 1900-2200 and not before start; agents are refused calendar access via agent token, bound agent name and registry JWT, each covered by a test.
