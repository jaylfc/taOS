### Added

- **Who does the work**: on a project's Overview tab, a table shows who claimed cards and who closed them, by name, from the last 500 board events. An unknown person reads "Unknown member". A count that has not arrived reads "Unknown", not 0.
- **What just happened**: the same page lists the last 20 events in plain words, such as "taOS dev Task claimed Fix the login page". A row about a card opens that card on the board, even when the title is not known yet.
- **Keys**: Tab reaches each row, the arrow keys move in the list, and Enter opens a card. On a phone the page is one column, each row is at least 44 px, and the card opens full screen with Back.
- **Agent path**: `GET /api/projects/{id}/community/stats` and `GET /api/projects/{id}/activity?limit=20` are session only today. An agent token is refused. Names come from `GET /api/agents/registry`.
- **Known limits**: the table counts only the last 500 board events, and the list is only the last 20 events. There is no chart.
