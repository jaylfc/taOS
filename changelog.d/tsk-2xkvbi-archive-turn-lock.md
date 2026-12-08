### Fixed

- Chat: concurrent posts no longer fail with "database is locked"; turn_index allocation and last-message updates run in immediate transactions with bounded retry, so no turn is dropped under a post burst.
