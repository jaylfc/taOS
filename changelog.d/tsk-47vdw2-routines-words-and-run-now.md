### Fixed

- Projects Routines tab: a schedule is read only when its five cron fields match a known shape whole, so "0 9 * * 1-5" reads "Every weekday at 09:00" and "0 3 * * */2" is shown as it is with "(Custom schedule)"; a minute that is not 0 ("Every day at 03:30") and weekend days ("Every weekend day at 09:00") read as words (tsk-47vdw2).
- Projects Routines tab: the next run is the controller's `next_fire`, shown in the person's own local time ("Today 17:00", "Tomorrow 04:00", "Mon 28 Dec, 04:00"), and "Not planned" when there is none; the app no longer works out a next run of its own (tsk-47vdw2).
- Projects Routines tab: Dismiss on the Run now error now takes the banner away (tsk-47vdw2).
- Projects Routines tab: Run now no longer stays busy for ever when the list is refreshed or another project is chosen before the answer comes; a refresh no longer loses the answer of a switch or a delete. Only the running row shows it: its Run now button stays in its place, switched off, and reads "Running"; the other rows have Run now switched off meanwhile (tsk-47vdw2).
- Projects Routines tab: after Run now the card it made is shown with its title and "Open on the board"; the list is loaded again each time the tab is opened (tsk-47vdw2).
- Projects Routines tab: a webhook address can be shown and hidden again with a Show / Hide button; hidden, it is always 12 dots and the token is not in its accessible name. An assignee who is not known reads "Unknown" (tsk-47vdw2).
- Projects Routines tab: corrects the description of the first version, which said schedules were read from a list of common presets and that next run times were worked out in the app (tsk-47vdw2).
- Projects Routines tab: a refused Run now, switch or delete shows a plain sentence, such as "Could not run this routine. Try again in a moment.", and never the controller's own text such as "Conflict." (tsk-47vdw2).
