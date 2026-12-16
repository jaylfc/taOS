### Added
- Native desktop: the controller's own notifications pop up as toasts too. A decision an agent asks for shows
  Approve and Deny, answered with your session right from the toast; the kinds that need the Decisions app open it
  instead. A message from an agent in a direct conversation shows with an inline reply that is posted to the
  conversation. Your per-conversation notification level is kept, your own messages and agent-to-agent
  conversations are not shown, and if an answer is refused the toast comes back saying why.
  `TAOS_NOTIFYD_CONTROLLER_FEED=0` turns it off.

### Fixed
- Native desktop: an app can no longer close another app's notification with `CloseNotification`.
- Native desktop: `taos-notifyd` keeps your session when the controller hands it a new CSRF token. Before, the
  retry went out without the session cookie and the notification waited for the next attempt.
