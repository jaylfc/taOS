### Fixed

- Settings, Software update: the memory service (taOSmd) on the controller is now updated together with taOS. Before, it was skipped without a word unless two settings had been written into the configuration by hand. taOS finds the service, its folder and its Python by itself; the two settings `taosmd_dir` and `taosmd_restart_cmd` still win when they are set.
- After the restart taOS checks that the memory service really answers, with the new version. If it does not, the earlier version, its packages and the service are put back, and the message says whether the earlier version runs again.
- When something needs a person (local changes in the folder, no right to restart the service, a service that was not installed from its folder), there is one notification that says what. It goes away by itself after the next update that worked.
- A memory service on another machine is left alone and named as such. One that runs the newest version already is not restarted.
