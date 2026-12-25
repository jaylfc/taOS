### Added
- Screensaver access without pairing, hub side (tsk-ygd2aw): a paired computer can get a short, read-only key that lets its screensaver read the live activity of the person logged in there, with no pairing page, PIN or sign-in. The screensaver does not use it yet, and there is no settings page yet. The key opens one address only, lasts one hour, and stops working at the next request when the computer is revoked, blocked or removed, the sign-in from it is turned off, the account is removed or the person switches it off. By default an open computer may show names, open questions and each agent's current line, and a locked one shows nameless movement only; each person can change both, or turn it off, for their own computer accounts.

### Changed
- Removing an account now also deletes that person's computer links, sign-in opt-ins and screensaver rows. `cluster_sso.db` gains one table, added in place on existing databases.
