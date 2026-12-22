# Projects: Overview tab

Not built yet. This folder is where it goes: the project at a glance: what waits for you, how work moves and what just happened.

`TabInfo.qml` has `ready: false`, so the tab does not show. The card that builds it adds its engine under `src/`,
its fake and test under `tests/`, lists them in `tab.cmake`, sets `ready: true` and rewrites this file.
The rules every tab follows are in [native/README.md](../../../README.md#projects-tabs).
