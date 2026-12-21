### Fixed
- Native desktop, Messages: scrolling back through history no longer gets stuck
  loading when the live connection comes up or reconnects while an older page is
  on its way, or when you switch conversations during the load. A send that
  fails at such a moment is now reported instead of staying on "sending". A
  reconnect also keeps the older messages you had already scrolled to, unless
  more than a full page (50 messages) arrived while offline, in which case the
  view restarts from the newest page so that no gap is shown.
- Native desktop, Messages: an older page no longer repeats the oldest message
  on screen (which made the page one message short). The message time used as
  the history cursor could move by one step while the desktop client read it.
  Both fixes arrive with the normal desktop update: no settings or server
  changes, and the `chat.messages` operation takes the same arguments.
- Native tests: the Messages day label test no longer fails in the first hour
  after local midnight, and mesh tests running at the same instant can no longer
  share one temporary data folder. Mesh access rules were checked and were not
  at fault.
- Mesh: newly received Meshtastic positions are stored as the closest number to
  the radio's value (51.45, not 51.449999999999996). Records already stored are
  not rewritten.
