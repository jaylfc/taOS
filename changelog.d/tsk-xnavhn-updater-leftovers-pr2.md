### Fixed

- Update: the "the sign-in files now in place cannot report a sign-in" history line is written once even when the commit is cut inside finish() and re-run by recovery, instead of twice.
- Update: each finished switch keeps the last three undo folders and removes the older ones, so they no longer pile up; the folder a cut left half done is kept.
- Update: "Go back" pressed again after a cut that already finished the go back says the desktop is back on the earlier version, instead of reporting that there is no earlier version and failing.