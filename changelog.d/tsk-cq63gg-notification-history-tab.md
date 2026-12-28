### Changed

- tsk-cq63gg (jaylfc/taOS#2143, HYBRID per Jay's 12-10 ruling on PR #4805):
  the Notifications app grew Inbox/History tabs, and the History tab is a
  compact preview: the last 20 notifications newest-first plus a "More
  history" button that opens the full Notification History app. The standalone
  Notification History app (tsk-i5gygp) stays as the full view with filters
  and search; `notification-history` opens it directly and the legacy
  `notification-archive` id redirects to it (no section declared, so the
  anti-inert-section gate c01c1e5 stays strict). The notification centre's
  "View history" button opens the full History app as before.
