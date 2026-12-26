### Fixed
- Back button from desktop no longer returns to lock screen. Successful unlocks now use `location.replace()` instead of `location.assign()`, and a `pageshow` listener on the lock screen detects back/forward navigation and redirects authenticated users to the desktop.
