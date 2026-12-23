### Fixed

- Native Notifications history page is now built with a View history button that opens a full history page inside the same window
- Includes back control at top left that returns to the inbox as it was
- Filters: search (250 ms after typing stops), source, level, date range (all time, today, last 7 days, last 30 days, custom) and state (all, unread, archived). Clear filters resets all of them
- 50 rows per page with `before` paging, no row shown twice; changed filter drops in-flight answer
- Rows show level in words, title, source, time and message; a row expands to the full message
- Loading, empty, nothing matches, and failure with Try again all have their own state; failed Load more keeps the rows
- Taos.http query uses one source and one level at a time (cannot repeat a key); limit written in parity file
- The start argument `--history` opens the page directly
