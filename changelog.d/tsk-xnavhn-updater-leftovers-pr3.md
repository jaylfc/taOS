### Fixed

- Update: the wait for the dpkg lock now takes the lock the way dpkg and apt do (fcntl record locks), so another installation really is waited for; flock was a different kind the two did not see.
- Update: that wait releases the lock again at once instead of holding it over the updater's own apt, which would have waited for us and failed.
- Update: the journal reader and the failed-sign-in judgement moved into their own module (taos_update/signins.py); no change in behaviour.