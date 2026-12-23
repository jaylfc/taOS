### Added

- **Projects Activity tab**: Shows project history in plain words, grouped by day, newest first.
  - **What**: Activity feed with kind-to-word mapping, day grouping, load more up to 500, person/kind filters
  - **Where**: Native apps/projects/activity tab; route `GET /api/projects/{id}/activity?limit=`
  - **Why**: Replace raw JSON data with plain human-readable sentences; group events by day for readable history
  - **Keys**: TabInfo.qml `ready: true` to show; activitywords maps kinds to words; ActivityEngine fetches/groups/filters; ActivityRow shows kind glyph, person, identifier
  - **Agent path**: `GET /api/projects/{id}/activity?limit=` — session only today; route refuses agent tokens for `limit < 100`
  - **Phone differences**: One-column layout; detail as bottom sheet/page with Back; touch targets ≥44 px; no sideways scroll
  - **Known limits**: Route requires `limit >= 100`; engine starts at limit=20, steps to 500; scroll preserved on refetch; unknown kinds → dots→spaces, never raw JSON
