# Store

The Store of the native desktop. The left column, from top to bottom:

- Discover
- Apps: desktop programs, apps on the controller and web apps in one list, with a chip for each category that has an app. The web apps a person added stand above the list and are managed there.
- Agents, Models, Tool servers
- taOS: Studios (only when the catalogue has one), Plugins, Themes
- Yours: Installed, Updates

The chips and their words are in `src/storecatalog.cpp` (`appChips`). They follow `APP_CHIPS` of the web Store
(`desktop/src/apps/StoreApp/sections.ts`): change both together. `--section webapps` still works and opens Apps.
Which part of the web Store has which native part is in `../PARITY-store.md`.

## Search index of Flathub and Debian

The Store searches all desktop programs of Flathub and Debian in one index of its own,
`$XDG_CACHE_HOME/taos/store/index-v1.sqlite`. A separate program, `taos-store-index`, reads the
catalogues on the disk and writes the index beside the old one, then puts it in place. When a
catalogue is damaged or breaks off, the program stops and the old index stays.

`SysIndex` (`src/systemapps/sysindex.h`) is the part inside the Store. It looks at the names, sizes
and dates of the catalogue files. When they differ from the ones the index was built from, it starts
the program once and keeps answering from the old index until the new one is there. Every search runs
in a thread of its own, so the window never waits for the disk.

`StoreCatalogues` (`src/systemapps/storecatalogues.h`) brings the catalogues here:

- Flathub: it adds Flathub to the person's own Flatpak folder and refreshes the catalogue once a day.
  This needs no administrator. After a failure it tries again by itself.
- Debian: apt brings the catalogue with its normal refresh, because the `appstream` package asks for
  it. The Store only looks whether it is there.

`SystemAppsModel` (`src/systemappsmodel.h`) is what the pages show: the programs below the Store's own
entries on Apps and in the search, 60 at a time, the next ones when the page nears its end.
`qml/SystemAppsList.qml` keeps only the rows near the window alive. Only the program itself switches
this on (`StoreEngine::useSystemApps()` in `main.cpp`), so no test reads or fetches the catalogues of
the computer it runs on. The page of such a program shows what it is and where it comes from.
Installing from there is not built yet, and the page says so.

The words of a catalogue are plain data, so a page shows them as plain text, never as rich text. Markup
is taken out, lengths are limited, an icon must lie in the folder of the icons, and only `http` and
`https` home pages are kept.
