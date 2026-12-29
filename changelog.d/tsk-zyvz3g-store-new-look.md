### Added

- Store (web): every app now has its own page with its picture, what it needs to run, version, licence, stars and description. Click a row's name, choose "Look closer" on the featured app, or press Enter on the row. The arrow or Escape goes back to the same row.
- Store (web): right-click a row, press the menu key or Shift+F10 on it, or hold it on a touch screen, for Look closer, Get (or Try again, Deploy in Agents, Remove) and Open website.
- Store (web): a "Themes" section lists the themes and applies one in place.
- Store (web): when the controller cannot be reached, the Store says so, offers "Try again" and does not claim anything is installed.

### Changed

- Store (web): new look, matching the native Store. Sections are Discover, Apps, Agents, Models, MCP Servers, Plugins, Themes and Studios, then Installed and Updates under "Yours". The former Services and Dev Tools sections are now filters inside Apps.
- Store (web): apps are listed as rows with one "Get" button instead of cover cards. "Uninstall" is now called "Remove"; as before it is one click and calls the same controller route. The licence and country questions before an install are unchanged.
- Store (web): the machine filter is labelled "Show what runs on", and an app's page says whether it runs well on the chosen machine when the catalogue knows.
- Store (web), phone: the bottom tab bar and its Search tab are replaced by a search field and a row of section pills above the list, and an app opens as a page with a way back. The Installed button sits at the top. Tap targets in the pill bar are 44 px high.
- Store (web), desktop: the side column lists the sections with their counts and shows the controller at its foot; in a wide window the lists run in two or three columns.
- Store (web): limitations. There is no "Web apps" section, and no Open or Update button for an installed service, because the web desktop has no way to do either yet; Installed says "Installed" and Updates lists the newer version. On a phone a framework row says "Installed" and "Deploy in Agents" is on the app's page. The right-click and long-press menu uses the shared menu, whose entries are smaller than a comfortable finger target.
- Store (web): upgrading needs nothing: installed apps, remembered device and backend filters and accepted licences are kept. Installing still goes through the same controller routes, so agents and scripts that use them are unaffected; no new action was added for agents.

### Removed

- Store (web): buttons that did nothing are gone (Preview and Notify me in Studios, the Studios header links, and Get on the example community studios and layouts, which are now labelled as not available yet).

### Fixed

- Store (web): an app without a picture shows its initials instead of an empty or broken image, also while its icon is still loading.
- Store (web): Get installs on the machine of the list or shelf you are on, also on a phone's Discover with one device chosen. A machine picked on an app's page applies to the Get on that page only.
- Store (web): a model's page shows the same "will not run" or "may run slowly" reason as the controller's check for the chosen machine, and a machine whose hardware is unknown is no longer reported as not fitting.
- Store (web): the Discover shelf of plugins and tool servers links to both lists; the Dev Tools and Services filters also apply to apps that do not fit, and the long "show" button wraps on phones.
- Store (web): the right-click menu keeps the entry you chose while an install reports progress (all apps' menus).
- Store (web): a theme that could not be saved says so and can be applied again, and applying a theme ends a preview left open in Settings.
- Store (web): the chosen device and backend filters are remembered again after a reload (they were overwritten on start), a queued licence or country question is no longer shown as saving, typing in search keeps the focus, "Try again" also reloads the updates of taOS apps, and keyboard focus is visible on a chosen filter.
- Store (web): remembered filters are read and saved only once the controller has answered with its machines and catalogue, and browsing a section without the chosen backend no longer forgets it.
- Store (web): "See all" under Popular shows everything the shelf showed (the shelf now lists apps only), and going back from a page opened with "Look closer" returns the focus to that row.
- Store (web): an app you just installed or removed keeps its new state when a list asked for earlier arrives late, and an older list no longer replaces a newer one.
- Store (web): the warning about a theme that could not be saved, and its Apply, are still there after you look at another page; an older Apply that fails late no longer replaces it.
- Store (web): the side column names the machine that Get installs on for the page you are on (on an app's page the one picked there; on Studios and Themes the controller), and a filter you set while the Store was still loading is not put back.
- Store (web): a late answer no longer replaces the one "Try again" brought.
- Store (web), phone: after "Clear" in the device filter, Escape still closes the sheet.
- Store (web): installing a framework whose base image is already there no longer keeps asking about a download; after a minute without news it stops.
- Store (web): where an app runs is no longer filled in from an answer asked before you installed or removed it.
- Store (web): a picture from the web that you chose for a theme comes back when you return to that theme, as long as the page has not been reloaded meanwhile. Colour sets share that picture when you go straight from one to another.
- Store (web): after a theme that could not be saved, the way back in Settings leads to the last saved theme, also after a second Apply or when the list of installed themes did not come.
