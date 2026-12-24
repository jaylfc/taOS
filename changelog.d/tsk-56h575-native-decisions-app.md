### Added: native Decisions app new look

- Built the Decisions tab UI matching the approved pictures (Decisions.png and Phone2.png)
- Desktop: left sidebar with "Waiting for you" and "Answered" sections, right decision area max 660px wide
- Phone: one decision at a time with "1 of 3" indicator and back button to return to list
- Decision layout: who asks and when (large type), question, one-two line rationale, choices as full radio rows with "Recommended" marking, "Add a note" (one field), "Later" (closes, stays in list, nobody notified), "Send answer" (off until choice made, page never jumps)
- All question types supported: pick one, pick several, free text, approve/reject (tick/x with accessible names), requests for access
- Access requests: "Stanley wants to read your notes", one plain line per right, for how long, project choice where available, details behind "Show details"
- One honest number: everything that waits, access requests included. No raw project or decision ids
- Answers given anywhere (Slate, phone, notification) leave the list at once; if answered elsewhere while open, say so and by whom, do not send second answer
- Withdrawn ones and archive reachable by the clock button
- Uses shared parts from `native/apps/common/qml/Taos/Apps`: Look, Avatar, PillButton, TaosText, etc. No fixed colours; all map to theme tokens
- Light and dark themes implemented; empty, offline and very long text states included

### Changed: decisions QML component

- Rewrote `native/apps/projects/decisions/DecisionsTab.qml` with the full native decisions UI
- Updated layout to match gen2.py/gen.py specifications (colours, spacing, typography)
- Integrated with shared theme tokens instead of fixed values

### Changed: test suite

- Added `native/ci/test_look_decisions.py` with red-first tests for each line of WHAT
- All tests verify role, accessible name, keyboard navigation, desktop and phone width
