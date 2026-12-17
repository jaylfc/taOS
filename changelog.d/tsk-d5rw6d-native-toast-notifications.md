### Added
- Native desktop: interactive toast notifications. The new `taos-toasts` shell component shows what `taos-notifyd`
  receives as layer-shell popups in the corner you choose, with up to three action buttons, an inline reply,
  grouping per app, hover to keep a toast, swipe or Escape to dismiss, and critical ones that stay until handled.
  `taos-notifyd` now sends ActionInvoked, NotificationReplied and NotificationClosed back to the app that raised the
  notification. Settings > Notifications (and `taos-toasts set|mute|dnd`) controls position, how long toasts stay,
  how many show at once, Do Not Disturb, per-app mute and which screens show them; Do Not Disturb and mute only
  hide the popup, the Notifications history keeps everything. Enable with `install-desktop.sh --with-notifyd`.
