### Fixed

- Updates: two looks for a new version at the same moment (two open Settings windows, or the check in the background while an update is being planned) could end with "The newest version could not be fetched: bad object". Every fetch the controller makes in its own folder, and in the one of taOSmd, now waits for its turn: Check for updates, Install update, changing the branch, the check in the background and the update of the whole cluster. In Settings a fetch that hangs now ends after two minutes with a message, where it had no limit before. Nothing to set.
