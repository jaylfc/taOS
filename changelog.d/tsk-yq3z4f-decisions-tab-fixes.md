### Fixed

- Fixed empty decision rows by renaming `required property var row` to `required property var decision` in DecisionRow.qml and declaring `required property var modelData` in the delegate, preventing Qt from using the Loader's `modelData` instead
- Replaced `Look.radiusPanel` with `Look.radiusCard` (detail pane) and `Look.radiusRow` (rows and skeletons) across 3 locations
- Fixed glyph names: `refresh-cw` → `refresh`, `external-link` → `external`
- Added touch-interactive scroll bar: `interactive: Look.phoneRoom(Window.width) ? false : undefined` on vertical scroll bar
- Replaced hand-made state filter and search field with shared `TaosCombo` and `SearchField` from Taos.Apps for consistent font rendering
- Centred "Select a decision" text in empty panel via EmptyState alignment
- Fixed app launcher failure message: shows plain sentence naming the app, raw text goes to qWarning only
- Fixed fake Projects controller: requests recorded in fake's own state, `stats()` returns `decisions_reqs`, `withdrawn_reason` → `withdraw_reason`
- Fixed `detachStream()`/`attachStream()` client tracking with `QPointer m_attachedClient`, also in destructor
- Implemented arrow key navigation through the list via `Keys.onUpPressed`/`Keys.onDownPressed`
