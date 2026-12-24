### Added

- Notification feed engine: clearAll() with delay, clearPending tracking, undoClear, flushClear, and clearFinished signals. Clearing respects filters and waits-for-answer sources. Window close inside the clear timer sends the clear before hiding.
