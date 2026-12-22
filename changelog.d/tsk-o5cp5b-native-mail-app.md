### Added
- New native Mail app (`my.taos.mail`) with 3-pane desktop layout (sidebar, message list, reader), adaptive mobile layout, compose/reply/send sheet, full AT-SPI accessibility, and keyboard shortcuts (C/Ctrl+N compose, R reply, J/K next/prev, / search, Ctrl+Enter send, Esc close).

### Fixed
- MailEngine typed accessors (`accounts()`, `messages()`, `folders()`) for test compilation.
- Bare-letter shortcuts (C, R, J, K, /) now disabled when any text input has active focus.
- Removed unused `objectName: "mailWindow"` from Main.qml.
- Fixed stray space in `mailmodels.cpp` char literal.
- ComposeSheet scrim MouseArea marked `Accessible.ignored` for clean AT-SPI tree.
