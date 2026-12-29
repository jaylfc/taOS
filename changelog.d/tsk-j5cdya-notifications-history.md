### Added

- **Notifications has a History page.** The controller keeps what you clear, but no screen showed it. The Notifications app now has a clock button named "History", between "Clear all" and the filter (on a phone it stands beside the filter; "Clear all" stays in the menu there).
  - **What is in it:** every entry the controller keeps for you, cleared or not, newest first, under day headings ("Today", "Yesterday", "3 December", with the year for an earlier year). Rows show the picture, title, clock time and message like the list's; they have no buttons and no unread dot.
  - **Nothing is cut off the end:** 50 entries come at a time and "Show more" goes on to the very first one.
  - **Search:** the field asks the controller shortly after you stop typing, so it covers all entries and not only the ones on screen. It matches titles and messages.
  - **Opening:** a row that has something to open opens it, by press or by Return or Space. A row with nothing to open is plain text.
  - **Keyboard:** the list is one Tab stop; Up, Down, Home and End walk it. Escape empties the search, and with an empty search goes back. The focus returns to the clock button.
  - **States:** "Loading..." the first time, "No notifications yet", "Nothing found", "Can't load the history" with "Try again", and "Try again" on the "Show more" button when the next page fails (the rows stay).
  - **When it asks:** only while you open or use the page, and again each time it is opened. Signing out drops what it held. The Undo bar for a clear that is still pending belongs to the list and is not drawn over the History page.
  - **Small windows:** in a narrow window the search field has its own line, so the title is never cut.
  - **The list's head in a small window:** the title "Notifications" shrinks a little further before it gives up, and when it still does not fit beside the buttons (a wide font, a long translated word, the "paused" label) the buttons move to a line below it. Before, the title could run into "Clear all".
  - **Focus is never lost:** when "Show more" goes because the last entry has arrived, the keyboard focus moves to a row; "Try again" hands it to the Back button.
  - **Agent path:** the page reads `GET /api/notifications/history` (`state=all`, `q`, `before`, `limit`); an agent or script with the owner's session or local token can ask the same route. No controller change.
