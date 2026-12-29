### Fixed

- **A question from an agent now waits for you (native desktop).** It used to leave the dock pill after a few seconds,
  like any message. It now stays until you answer it, dismiss it or the agent withdraws it. On a screen without the
  pill its pop-up stays too. Ordinary messages leave as before.
- **A question answered somewhere else disappears here.** Answer it on your phone, in the web desktop or in a chat and
  it leaves the pill and the pop-up on this computer, and its bell entry is marked read. After the connection to your
  controller has been lost, the desktop checks again which questions are still open. No restart or setting is needed
  beyond the usual update.
- **A login code no longer vanishes with its pop-up.** The code used to leave the pill when its pop-up timed out, often
  before you could press Copy. It now stays until you copy it, for two minutes at most.

- **With two questions waiting, the pill's buttons answer the one you see.** They could stay tied to the previous
  question and then do nothing when pressed.

### Changed

- A login code, the volume level and the brightness level are shown over a waiting question for as long as they last,
  then the question returns. While a question waits, the music and timer card does not open.
- Known limits: questions asked before you signed in, or before the desktop started, are still only counted on the
  Decisions icon and do not appear in the pill. A pairing or access request answered elsewhere can still stay here.
  While a question waits on a screen with the pill, other messages that arrive there are not shown by the pill or as a
  pop-up.
