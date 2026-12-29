### Fixed

- Updating an app or a theme can no longer lose anything when the power goes or taOS stops in the middle: what the app saved is written to the disk before the old version goes, and at the next start an unfinished update is taken back.
- A file that an app saves while it is being updated is kept, whether the update goes through or not. After a stop at the last moment, the installed files and the recorded version agree, and an older copy never replaces the present one at a later start.
- Installing, updating and removing the same app now take turns, and a theme that could not be registered leaves the previous one in place.
- Themes with a very long name from older versions can be shown and removed again.
