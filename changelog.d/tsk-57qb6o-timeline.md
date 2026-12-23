### Added

- Projects: a Timeline tab. It shows a project's cards over the past only: a bar from claimed to
  closed, open work running to now, and marks for created and closed. A card that was never claimed
  shows its marks only, never an invented bar. Ranges are this week, this month, this quarter and
  Today; the arrows move the range. It pages the controller with updated_since and before and stops
  at a stated cap of 20 pages (2000 cards), saying so in words when the cap is reached.
  Keys: arrows move rows and the range, Enter opens the row (the card on the board), Esc goes back.
  Phone: the same rows as a plain one-column list, a detail page with Back, 44 px targets, no sideways
  scroll. Every colour, radius, space and size comes from Look, so it follows the theme. Loading is
  skeletons, an empty range is an EmptyState, a refusal or an offline controller shows the reason with
  Try again, and an unknown person is shown as unknown, never as a guess.
  Agent path: GET /api/projects/{id}/tasks?updated_since=&before=&limit= (the same rows; the route
  runs with a person's session and a token without the scope is refused). Known limit: the past only,
  there are no planned dates, and it stops at 20 pages.
