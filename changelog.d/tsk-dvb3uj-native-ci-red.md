### Fixed
- Native desktop, Messages: scrolling back through history no longer gets stuck
  loading when the live connection comes up or reconnects while an older page is
  on its way, or when you switch conversations during the load. A send that
  fails at such a moment is now reported instead of staying on "sending". A
  reconnect also keeps the older messages you had already scrolled to, unless
  the newest page (50 messages) no longer reaches back to them, for example
  when 50 or more arrived while offline: the history then restarts from the
  newest page so that no gap is shown.
- Native desktop, Messages: a message that arrives while a conversation is
  opening or reloading no longer disappears, and neither does your own message
  confirmed at that moment, an agent's finished answer, the text streamed so
  far, or an edit, deletion or reaction.
- Native desktop, Messages: messages sent while the connection was down now
  show after it returns, also in a conversation that was empty or still loading,
  and the new-messages line counts them when the conversation was still loading.
- Native desktop, Messages: opening a conversation ends at the newest message.
  With long messages of uneven length, or on a busy machine, the view could stop
  short of the end and stay there.
- Known limitation: if the connection loses messages without the app noticing,
  then exactly one later message gets through and exactly 49 more are lost, the
  lost ones stay missing until you switch to another conversation and back.
- Native desktop, Messages: a reload (reconnect or refresh) no longer jumps to
  the newest message while you are reading earlier ones. You stay on the same
  message; if you were at the bottom you stay at the bottom. If that message is
  gone because the history restarted, you are taken to the newest.
  Long messages you had expanded stay expanded, and the new-messages line stays
  where it was.
- Known limitation: on the older messages that are kept, an edit or deletion
  made while you were offline does not show until you switch to another
  conversation and back.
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
