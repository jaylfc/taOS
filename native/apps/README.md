# Native apps

Each first-party native app lives in its own folder under `native/apps/`. Adding
an app should not require editing the shared installer or screenshot lists.

## Add an app

1. **Folder**: create `native/apps/<name>/` with a `CMakeLists.txt` that defines
   the app target (use `taos_add_native_app` / the common helpers like the other
   apps). `native/apps/CMakeLists.txt` auto-adds every direct child that contains
   a `CMakeLists.txt` (`CONFIGURE_DEPENDS`, sorted). `common` is added first and
   `tests` last. `activity` and `settings` stay excluded there because CI builds
   them as separate projects.
2. **Desktop file**: add `native/apps/desktop/my.taos.<id>.desktop`. The file
   name is the installed app id. `install-apps.sh` takes the binary name from the
   first word of `Exec=` and installs the wrapper, desktop file and icon for
   every `my.taos.*.desktop` it finds.
3. **Icon**: add `native/apps/icons/hicolor/scalable/apps/my.taos.<id>.svg`
   (and bitmap sizes under `icons/hicolor/<N>x<N>/apps/` if needed). The
   installer copies the icon set automatically.
4. **Tests**: add tests under `native/apps/<name>/tests/` or
   `native/apps/tests/` and register them in CMake. Names matching `apps_*` or
   `tst_apps` run under `native/apps/check.sh`.
5. **Shots script** (optional): add `native/apps/<name>/tests/shots.sh
   <apps-build> <out-dir>`. `native/ci/shots.sh` runs every app shot script it
   finds with those two arguments. `projects` is run with a `quick` third
   argument in CI (its default is the full matrix); an app that needs different
   arguments keeps an explicit line in `native/ci/shots.sh`. Apps with no shot
   script (for example `taostask`, `setup`) are skipped, not failed. The Store
   also has `store/tests/shots_states.sh <apps-build> <out-dir> [WxH ...]`
   (build the `store_shots` target first), which draws every state of the page,
   dark and light; its look is described in `PARITY-store.md`. The pictures are
   drawn in Inter, taken from `STORE_SHOTS_FONT_DIR` (default `~/.fonts`).
6. **Parity file**: add `native/apps/PARITY-<name>.md` describing what the
   native app matches and what is intentionally different.

## Build and test

```sh
QT_PREFIX=$HOME/qt612/6.12.0/gcc_64 BUILD_DIR=$HOME/lane-build/apps JOBS=2 nice -n 19 native/apps/check.sh
bash -n native/apps/install-apps.sh && bash -n native/ci/shots.sh
ctest --test-dir $HOME/lane-build/apps -R 'apps_registration' --output-on-failure
```

`check.sh` runs tests whose names match `^(apps_|tst_apps)`.

A test that loads an app's window more than once goes through `AppHost` (`tests/apphost.h`). It has Qt collect script
garbage in one go: Qt 6.12 can crash in `~QQmlEngine` when an engine is deleted between two slices of a collection.

## Shared pieces for pages and sheets

In `common/`: `FormSheet` (a sheet that asks for something), `CardGroup` and `CardRow` (one fact or setting per row on a rounded card), `NoteCard` (a state said in words, with one button) and `TaosSwitch`. Use these before drawing your own.

## Weather

The native Weather app (`weather`, `taos-weather`) follows the same steps as the other apps above; see `../README.md` for its entry.

## Messages

The native Messages app (`messages`, `taos-messages`) provides message actions via a dimmed long-press action sheet with message preview on phone and a compact non-dimming menu (right-click or hover buttons) on desktop. Actions cover five quick reactions (no full emoji picker yet), reply, copy, edit, pin, mark unread from here, and delete (kept in place as "Message deleted"). In-conversation search (header search button or `Ctrl+F`) queries `/api/chat/search`, jumps to matches (loading earlier pages when needed), and highlights the target message; `--message <id>` deep-links directly to a message.

## Agents

The native Agents app (`agents`, `taos-agents`) reads the unified agent list via `agents.directory` (`GET /api/agents/directory`), showing both deployed and outside agents, refreshing on `agents.status.changed` and `agents.view.changed` events plus polling. On older controllers returning 404 it falls back to `agents.list`; 401 and 503 errors are shown directly, and `incomplete` answers keep the last complete list. Outside agents have no lifecycle buttons. Under the Organise menu (hidden on older 404 controllers), you can rename how an agent is shown (`F2` or Rename), attach/create/delete coloured labels and filter by label, hide agents into the collapsible `Hidden (n)` footer where you can show them again, and organise agents into coloured groups with custom order and colours. You can also drag agents and groups to reorder them (mouse move with left button on desktop; press-and-hold then move with a finger on touch devices, while quick swipes scroll); dropping shows a 6-second Undo bar in the sidebar that reverts only the last drag if no newer change replaced it.
