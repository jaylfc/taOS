### Fixed

- Project task list paging: `before` now returns the N rows immediately before the cursor (not the oldest N), uses a `(created_at, id)` tiebreaker so same-timestamp rows are not dropped, rejects an unknown `before` id with 400, and enforces `limit` in the 1..500 range.
