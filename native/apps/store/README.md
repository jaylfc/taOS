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
