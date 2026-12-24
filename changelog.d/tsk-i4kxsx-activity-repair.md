### Fixed

- **Projects Activity tab (native)**: the page now loads when it shows (its engine was bound to itself) and follows a change of project, throwing away an answer for the old one.
  - Names come from the project's members and the agent registry; only an actor in neither reads "Unknown". The person filter goes by actor id, the kind filter by the raw kind.
  - No more two second poll: the tab asks once each time it comes on screen, then again when the board hears a change to the project, at most once every two seconds; a change during a request leads to one more request.
  - The first request asks for 100 entries (then 250, 500). A refresh keeps the rows and the scroll position; the skeleton shows only before the first rows.
  - A row about a card shows the card's title, never an id, and opens the card on the board; a row without a card cannot be pressed. The row takes its own press and leaves Escape to the page.
  - One column: filters, list, Load more under it.
