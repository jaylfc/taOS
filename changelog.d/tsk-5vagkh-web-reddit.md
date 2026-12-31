### Changed
- Reddit has the new look, on the desktop and on the phone: subreddits, saved posts and monitored threads in one list, posts as cards with a menu (right click, or press and hold), and the thread as a page of its own.
- "Add subreddit" takes `Name`, `r/Name` or a pasted address, says why a name cannot be used, and opens one that is in the list already.

### Fixed
- Without a connection, or when Reddit refuses, the app said "No posts found". It now says that the posts could not be loaded, with "Try again".
- The search on the phone's first page did nothing. It searches all of Reddit now.
- A monitored thread opens; before, its number was taken for the name of a subreddit.
- "Open on Reddit" and "Save to Library" of a link post use the thread, not the page it links to.
- A save, re-ingest or deletion that fails says so, on the thread it belongs to, and can be tried again.
- On a phone, replies to replies stay readable; each level cost a finger's width before.
- Subreddits with a name of two letters can be added.

### Removed
- The line "History, last 30 days of reads", which had nothing behind it.
- The link "Connect Reddit account", which led to an error page: the controller has no sign-in to Reddit yet.
