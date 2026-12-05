### Added

- **Launcher and dock: every app shows where it runs (location pill)** — apps from different locations (host, app-group, container, VM, device, web) are now distinct everywhere: the launcher shows both with location pills, the dock shows separate icons when both are pinned or running (each window grouped under its own copy), tooltips and accessible names include the location, and a small corner mark identifies the source. The same app from two locations no longer folds by app_id alone. A new agent tool `list_apps_windows` returns apps and running windows with their locations.
