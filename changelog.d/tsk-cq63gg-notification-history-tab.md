### Changed

- tsk-cq63gg (jaylfc/taOS#2143): Notification History is now a tab inside the
  Notifications app instead of a standalone app. The Notifications app grew
  Inbox/History tabs; the `notification-history` and legacy `notification-archive`
  ids redirect into it via APP_REDIRECTS carrying `section: "history"`, which the
  app consumes (the anti-inert-section gate c01c1e5 is satisfied by the tab
  tests). The standalone Notification History manifest entry is removed per the
  tiering model; its component stays exportable as `NotificationHistoryPanel`
  for the tab and back-compat. The notification centre's "View history" button
  now opens the Notifications app on the History tab.
