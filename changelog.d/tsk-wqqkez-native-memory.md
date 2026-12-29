### Added

- **Memory app on the native desktop (tsk-wqqkez)**: `taos-memory` (`native/apps/memory`) shows whether
  memory works and what needs attention, the sorted sessions by day or by search, how sorting works with
  the ways to run it, each agent's memory settings, and the settings the memory service describes. It has
  a desktop layout and a phone layout. The web app was the only place for this before.
- **What it matches and where it differs** from the web app is listed line by line in
  `native/apps/PARITY-memory.md`. It reads the field names the controller really sends, sends a range
  with an empty end as ending today, rebuilds through the rebuild route after a question that names what is
  replaced, sends only the settings that changed, and never saves over agent settings it could not read.
- **Nothing is deleted** by the app. Failed reads are said in the app's own words, and secret-looking text in records is shown as hidden.
- **Native client: memory**: the `memory.*` operations in `taos-client`, its C interface and the Qt
  wrappers, for agents as well as the window.
- **Shared parts**: card group, card row, note card, sheet and switch are in the common app library.
- **Upgrade**: nothing to do; the app installs with the other native apps.
- **Limitations**: the controller reports no search index, summary store, pipeline stages or recent errors,
  so these read "Not reported" or are absent; processing tier and the summaries switch are never sent by any
  face and are left out; no part of the controller or memory service acts on an agent's stored strategy or
  layers; a service known only by a numeric address is shown as "On another computer".
