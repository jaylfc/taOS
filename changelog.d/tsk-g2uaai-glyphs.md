### Added

- Shared icons for the native apps: folder, file, upload, image, calendar, list, pin and repeat, ready for the Projects tabs and any other app (`Glyph { name: "..." }` in `Taos.Apps`). Also send, chevron-left, stop, pause and restart, which apps already asked for.
- In a phone sized window (under 720 px wide) the small shared controls now answer to a tap anywhere in at least 44 by 44 px: buttons, pill buttons, checkboxes, drop-downs, text fields, segmented controls, "see all" links, a card's menu button and the inspector's close button. They look the same. Sidebar rows become 44 px tall there, with the same highlight as before. Desktop sized windows are unchanged.
- Developers: a test now fails when an app names an icon that does not exist, and an unknown name logs a warning.

### Fixed

- The send button in Messages, and the back-to-list and send buttons in Survival, were blank because their icons did not exist.
- Icons sat in the top left corner of buttons that were larger than the icon (card menus, close buttons, back arrows, the sidebar rail, search and copy in Messages). They are now centred.
- A straight line stuck out past the rounded top corners of every card.
- Empty and error states sat left of centre when the page gave them more width than their text needed.
