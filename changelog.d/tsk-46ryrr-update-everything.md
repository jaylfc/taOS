### Added

- Settings, Software update (web, desktop and phone): one card "Update everything" for the controller and all paired workers. It says from which day's version to which day's version, lists every machine with its state, and one press updates them one after the other, the controller first. You can close the page; it goes on by itself.
- When a machine does not come back healthy, everything stops there. The card says what happened and whether that machine went back to its earlier version, and offers "Try again", "Leave it out" and "Stop here".
- While the controller restarts, the card stays and says so. A check that failed says "Could not check for updates" with the reason and can be repeated at once.
- `GET /api/updates/plan` also gives the date of the new version (`target.date`) and of the version each machine runs (`running_date`), in UTC, or `null` when it is not known.

### Changed

- The former "Install Update" button of the controller alone is shown only by a controller that does not have the update plan yet. Only an administrator sees the buttons; others see the state. The phone still updates through its own updater.
