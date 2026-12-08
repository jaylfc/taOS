### Added

- taOStalk P1b web parity (tsk-sx6kha): per-channel notification-level menu (all / mentions / mute) in channel settings, wired to the P1a notification-level routes.
- Live @mention badges in the sidebar, fed by unread_tick frames from the P1a backend and seeded from the /unread payload.
- Hover titles on reaction chips naming every reactor (who-reacted-on-hover parity).
- Up-arrow on an empty composer edits the caller last message in the selected channel.
- Alt+Up / Alt+Down cycles channels in sidebar order.
- #channel and :emoji: autocomplete in the composer, next to the existing @mention popup.

### Fixed

- Composer token insertion replaces the whole word the token lives in (review blocker A): inserting a #channel or :emoji: candidate no longer splices from the caret, so "#general" typed with the caret after "#gen" produces "#general " instead of the buggy "#general eral ".
- @mention autocompletion keeps the pre-P1b non-whitespace non-@ charset (review blocker B): "@user." with a trailing dot autocompletes again; #channel slugs and :emoji: shortcodes keep the stricter [A-Za-z0-9_-] charset.
- The unread_tick WS handler folds ticks through the shared applyUnreadTick helper (review blocker C) so the tick-nav test pins the live badge path instead of a duplicated inline copy; reads the unreadRef / mentionsRef mirrors to avoid a stale closure in the long-lived WS callback.
- Alt+ArrowUp / Alt+ArrowDown channel navigation is no longer swallowed while a #channel / :emoji: / @mention popup is open (Caveling re-review blocker): the popup capture-phase key handlers now route through the shared popupKeyAction helper, which lets any modified arrow (Alt / Ctrl / Meta) fall through to the channel-nav handler instead of claiming it with preventDefault. Plain arrows, Enter, Tab and Escape still belong to the open popup.
