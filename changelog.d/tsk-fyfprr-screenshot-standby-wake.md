### Fixed
- Screenshots for agents work while the monitor is in DPMS standby: `taos-screenshot` wakes a standby display before a Spectacle capture and switches the monitor off again afterwards, and captures are time-limited so a hung capture cannot hold up the desktop. This covers standby wake-up and the capture time limit only, not every cause of a hanging capture.
