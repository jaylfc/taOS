### Added

- **The dock pill says how much waits for you (native desktop).** At rest it used to say "Nothing needs you" even with
  questions waiting. It now says "1 decision waiting" or "3 decisions waiting", the same number as on the Decisions
  icon (questions, pairing requests and, for an administrator, agent access requests). "Nothing needs you" appears only
  when your controller has said there is nothing. When the count cannot be read (signed out, controller unreachable)
  the pill says "Not connected". On a locked screen it says "Locked" and no number. On a dock at the left or
  right edge the pill shows a bell, in the accent colour when something waits, and screen readers hear the same words.
- **Press it to open Decisions.** While something waits, pressing the resting pill (pointer, Enter on the dock, or a
  screen reader's press) opens the Decisions app. With nothing waiting it opens the timer card as before.
- **Questions asked before you signed in now reach the pill.** When the desktop connects to your controller it asks for
  your open questions and shows up to ten of the newest, with the same buttons as a new one. A question you dismissed
  is not brought back while the desktop keeps running. No setting and no restart beyond the usual update.
- For agents: the same list is `GET /api/decisions?status=pending`.

### Fixed

- **A question in the pill no longer paints "Deny" bright.** The approving answer stands last and is the only bright
  one; a question without an approving answer has none. Enter on a question that has just arrived presses the refusing
  answer, or the first one, and never approves.
- On a large dock the second line of a question was cut off. It is drawn whole now.

### Changed

- A new timer cannot be started from the resting pill while something waits in Decisions, because a press opens
  Decisions then.
- A question you dismissed but did not answer is shown again after the desktop has been restarted.
