# taOS plugins (first slice)

Additions that live outside the OS and slot in through declared extension points. A plugin is a folder
with a `manifest.json`, installed **per person** in `~/.local/share/taos/plugins/<id>/` (never inside
`/opt/taos`, `/usr` or `/etc/taos`, so OS updates leave it alone). Its data lives in
`~/.local/share/taos/plugin-data/<id>/`; removing the plugin deletes both. Which plugins are switched
off (and why) is kept in `~/.config/taos/plugins.json`.

The first plugin is AirPods (`native/plugins/org.taos.airpods`). Its agent path is the generic one:
`taos-plugins state org.taos.airpods` and `taos-plugins call org.taos.airpods setMode anc` (its own
`taos-airpods` command lives inside the plugin folder and is not on PATH).

`install-update.sh --restart-pieces` (or `restart-desktop-pieces.sh`) restarts the session components,
so the plugin host starts after an update without a new login.

## Pieces

| Piece | Where | What it does |
|---|---|---|
| manifest + validator | `src/pluginmanifest.*` | reads and checks `manifest.json` (below); a plugin that fails a check is never loaded |
| registry | `src/pluginregistry.*` | install (copy beside, then swap in; links refused), remove (folder and data), switch on/off, notices; every face reads the same files and follows changes live |
| supervisor + host | `src/pluginsupervisor.*`, `taos-plugins host` | a session component (`taos-shell-session` starts it) that runs a plugin's engine only when a face asks (`Ensure`), gives it its data folder and bus name, restarts a crashing engine after 1, 2, 5, then 30 s, and after 5 crashes in 5 minutes switches the plugin off with a notice; stops an engine when its plugin is switched off or removed |
| faces' client | `src/pluginfaces.*` | what the bar and Settings use: the enabled plugins, their declarative sections, the engine's live state (read through typed helpers, so a wrong-typed value never reaches a widget) and its actions |
| command | `taos-plugins` | `list [--json]`, `install <folder> [--yes]`, `remove <id>`, `enable/disable <id>`, `state <id> [--json]`, `call <id> <action> [value]`, `host` |

The Store offers the packages a taOS build ships in `share/taos/plugin-packages/` (listed under Plugins
as "taOS plugin", apart from the controller's plugins) and installs one for the person who taps Get,
after showing what it adds to and what it asks for. Settings > Apps lists installed plugins (switch,
remove, notices); Settings pages draw `settings.panel` sections.

## manifest.json (schemaVersion 1)

| Field | Rule |
|---|---|
| `schemaVersion` | the number `1` |
| `id` | reverse-DNS, lower case: `org.example.thing` (the folder is named after it) |
| `name`, `version`, `author`, `description`, `license` | text; `name` and `version` required |
| `icon` | optional `.svg`/`.png` inside the folder (the Store shows it) |
| `taos_api` | `"MAJOR.MINOR"` it was built for. This host supports **1.0**. A plugin for another major, or a later minor, is kept installed but switched off with a plain notice ("needs an update"); its data is kept |
| `extends` | the extension points it uses: `audio.device`, `settings.panel`. Others are listed as not drawn and ignored |
| `engine` | `{ "exec": "bin/x", "args": [...] }`: a program **inside** the folder (relative, no `..`, not a link, executable) |
| `actions` | `{ "name": type }` with type `""` (none), `"s"` text, `"b"` on/off, `"i"` number: the only things faces and agents may ask the engine to do |
| `grants` | `[{ "id", "why" }]` with id `bluetooth.device`, `media.control`, `audio.state`, `notifications`. **Asked for and shown before install; not yet enforced by a sandbox** |
| `signature` | must be `"local"`: signing does not exist yet, so anything else is refused and nothing is ever shown as signed |
| `audio.device` | `match` (`uuids` and/or `modalias` prefixes of a BlueZ device), optional `glyph` (`earbuds`, `headphones`, `speaker`), optional `summary` (`"{key}"` text added to the device row) with `summaryIf`, and `section` (widgets) |
| `settings.panel` | `title`, `page` (`network` or `sound`), optional `visibleIf`, `section` (widgets) |

### Widgets (declarative; the face decides how they look)

Every widget may have `visibleIf`: `"key"`, `"!key"`, `"key==value"` or `"key!=value"` over the engine's state.

| type | fields |
|---|---|
| `status` | `text` with `{key}` filled from the state |
| `battery` | `cells`: 1 to 3 of `{ label, level, charging }` (state keys; a level below 0 reads "Not available", never 0%) |
| `segmented` | `label`, `options` (a state key holding a list, or a fixed list), `current` and optional `pending` keys, `labels` `{ value: { label, name } }` (short label shown, full name spoken), `action` |
| `toggle` | `title`, `note`, `bind` (key), `action` |
| `rename` | `label`, `bind`, `action` |
| `button` | `label`, `action` |

## The engine contract

An engine takes the bus name the host gives it (`$TAOS_PLUGIN_BUS_NAME`, always
`org.taos.plugin.<id>`) on the session bus and offers, at `/org/taos/Plugin`, interface
`org.taos.Plugin1`:

    GetState() -> a{sv}
    Invoke(s action, v value)          one of the manifest's actions; refuse others with a D-Bus error
    signal StateChanged(a{sv})

It also gets `$TAOS_PLUGIN_ID`, `$TAOS_PLUGIN_DIR` (its folder, to read its own manifest) and
`$TAOS_PLUGIN_DATA` (its data folder, also its working directory). It must keep its files there.

## What is not done yet (on purpose, this is the first slice)

No sandbox (grants are shown, not enforced); no store signing; only the two extension points AirPods
needs (`bar.item`, `agent.tool`, `files.handler` and the rest come later); no process-backed custom UI.

Because of that, only plugins that come with taOS can be installed: packages in `$TAOS_PLUGIN_PACKAGES`,
or `share/taos/plugin-packages` beside the program, in `/usr/local` or in `/usr`. The Store and
`taos-plugins install` refuse anything else until all of these exist: package signing, sandboxed grants,
a filtered session bus for engines, a check that an engine owns only its own bus name, a caller check on
the host's `Remove` and `SetEnabled`, and package size caps.

A plugin is always known by its folder's name. A folder whose manifest names another id is shown as
damaged, switched off, and can only be removed (which removes that folder, never the plugin it names).

## Tests

`tests/test_pluginmanifest` (every refusal), `test_pluginregistry` (install, switch, unsupported API
notice, damaged plugin, update in place, remove leaves nothing, refuses paths outside the folder and
links), `test_pluginhost` (engines on demand with their own data, crash back-off then switch-off, stop on
disable and remove, the faces' client, garbage state, live removal, and the command run as a program).
`../bluetooth/tests/test_pluginsection` draws every widget in the real sound menu against the host and a
fake engine. All on temporary folders and a private bus.
