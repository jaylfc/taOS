### Added

- Added shared ConfirmSheet component (`ConfirmSheet.qml`) with title, detail, confirmText, destructive, busy and errorText properties, and accepted/rejected signals. Regular and wider: centred dialog up to 420 px. Compact: sheet from bottom, full width. Focus starts on Cancel when destructive. Tab navigation stays inside, Escape and press outside reject, focus returns to the control that opened it. Busy disables both buttons and keeps the sheet open; errorText is shown inside and announced.
