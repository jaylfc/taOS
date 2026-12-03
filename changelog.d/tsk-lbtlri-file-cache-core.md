### Added

- File cache engine core (tinyagentos/filecache): metadata mirror of the home tree from the change feed, content cache with placeholder, cached, pinned and locally-modified states, file and folder pins, LRU eviction below 15 percent free space that never evicts unacknowledged or locally-modified content, stale refresh, and an offline edit journal that keeps both sides of a conflict.
