### Fixed

- Dock: every dock and taskbar tooltip now names where the app runs, using the same rule as the launcher pill (host apps say "This computer", an app-group app its group, a web app "Web"). App-group apps such as Chromium, whose entries carry X-taOS-AppGroup but no explicit X-taOS-Location, now show their group on hover, in their accessible name and as the G corner mark; a minimised-window cell keeps its title plus the location. The tooltip shows the location on a second line below the name, smaller and in the secondary text colour, rather than after it on one line.
