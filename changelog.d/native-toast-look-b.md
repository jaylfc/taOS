### Changed
- Native desktop: pop-up notifications have a new look. One rounded row, 440 px wide, with a round picture, the title
  over the text and the buttons at the right; on a phone-width screen the card fits the screen and the buttons move to
  a second row when needed. Colours follow your theme, light and dark. Toasts with nothing to press say how long ago
  they arrived. The app's name and "where it runs" line are no longer drawn (screen readers and agents still get them).
- Native desktop: a decision with one approving and one refusing answer shows a cross and a tick. Their names and
  tooltips are the answers' own words ("Approve", "Not now").
- Native desktop: the close cross on a toast is replaced by Hide, a small minus button at the card's top left corner
  (on hover or keyboard focus), so hiding can no longer be mistaken for rejecting. Swipe and Escape work as before,
  and hiding never answers anything.
- Native desktop: Reply opens its field in a second row with a round Send button; several notifications from one app
  show a second circle and an "N more" button that opens Notifications.

### Fixed
- Native desktop: a long question could be approved from a toast that showed only its first 120 characters. The toast
  now carries the whole question, shows its answer buttons only when all of it is visible, and offers only Open
  otherwise (no buttons at all for a question over 600 characters; answer it in Decisions).
- Native desktop: with reduced motion on, a card that had moved while it held the keyboard could stay on screen after
  it was dismissed.
