### Added

- Projects Routines tab: form for creating new routines with title, instructions, who (project members or nobody), and what starts it: a cron schedule, a webhook, or by hand (API)
- Projects Routines tab: preset buttons for common schedules - Every hour, Every day at 3, Every 15 minutes, Every week at a time - words update as you type and say UTC
- Projects Routines tab: custom cron expression field with five-input format; invalid patterns are refused with the controller's own message beside the field; no form data is lost on refusal
- Projects Routines tab: editing a routine uses PATCH with only the changed fields; empty values are dropped; the trigger kind cannot be changed once a routine is created - the form warns instead of pretending
- Projects Routines tab: after a webhook routine is made, its webhook address is shown with a Copy button; the hidden address is always 12 dots, revealed by Show/Hide, token not exposed in accessible names until copy
- Projects Routines tab: phone form opens as a bottom sheet with 44 px touch targets; single column layout; no sideways page scroll
- docs: agent-manual/projects/routines.md updated with create and edit route documentation
- README.md updated with create, edit, and preset documentation
- changelog fragment added for this change
