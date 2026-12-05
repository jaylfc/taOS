### Added

- one icon per app: dock groups every copy of an app (same app identity across host, app groups, other machines) under one icon, using desktop-file app id, StartupWMClass or X-taOS-AppId for identity with a per-app override table
- instance chooser: clicking an icon with nothing running shows a chooser with location pills (last used first, 'Remember my choice' tick sets per-app default); clicking with windows running groups all windows under the icon with distinct location marks
- right-click menu: 'Open from' lists every location, 'Default location' sets/clears remembered default, 'Show in Cluster' when Cluster app exists
- launcher: one entry per app with the same chooser behavior, locations shown as sub-items when searched
