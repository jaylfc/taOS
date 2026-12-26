### Fixed
- The container terminal no longer leaks a PTY when the client disconnects while the PTY spawn is still in flight: the spawn is shielded, and a disconnect during it still retrieves and closes the handle the worker thread produced.
