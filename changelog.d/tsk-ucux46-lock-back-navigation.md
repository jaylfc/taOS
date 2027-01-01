### Fixed

- **Lock screen: Back from the desktop no longer returns to the lock screen.** Successful PIN and swipe unlocks replace the lock page in session history instead of leaving it behind, and a lock page restored by a back/forward navigation checks `/auth/me` and re-joins the destination while the session is still signed in, instead of showing the lock face over a live session.
