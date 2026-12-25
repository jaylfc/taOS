### Added: head of page for notifications

- New top line above the notification list: "Notifications" title (26 px Bold, screen reader heading), "Clear all" PillButton (big, objectName clearAll), and filter RoundButton (glyph "filter", accessibleName "Show only some")
- Paused chip beside the title
- "View history" button removed (app does not exist)
- FilterMenu.qml added: popup with source filtering, level filters, and "Mark all as read"
- Logic.js updated with sourceName() function for plain-word source naming
- Empty state text changed from "Nothing matches" to "Nothing here with this filter"
- "Show everything" button added to replace "Clear filters"
- Clear all button text changes to "Clear these" when a filter is active
