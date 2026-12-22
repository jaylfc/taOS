# Projects: Members tab

Not built yet. This folder is where it goes: who is on the project (the Members button works today).

`TabInfo.qml` has `ready: false`, so the tab does not show. The card that builds it adds its engine under `src/`,
its fake and test under `tests/`, lists them in `tab.cmake`, sets `ready: true` and rewrites this file.
The rules every tab follows are in [native/README.md](../../../README.md#projects-tabs).
