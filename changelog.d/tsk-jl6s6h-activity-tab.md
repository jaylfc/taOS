### Added

- **Projects Activity tab (native)**: the project's history in plain words, newest first, under a heading per day.
  - Each row shows who, what and when, and the card's title when it is about a card. Two filters keep one person or one kind of entry.
  - It starts with 100 entries; Load more goes to 250, then 500. An entry of a kind the tab does not know reads as its name in words, never as raw data.
  - On a phone it is one column with large touch targets and no sideways scroll.
  - Route: `GET /api/projects/{id}/activity?limit=` (the controller keeps `limit` between 1 and 500). It answers the project's owner or an admin; agents have no path to it yet.
