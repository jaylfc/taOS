### Fixed

- When you tap a step of a coding session on a paired device and its result is
  in a line too long to be read, or too far behind the step, the answer now
  says so with `unread: true`.
  Before, it looked the same as a step that has not ended yet.
- For a long output, `left_out` now counts exactly the bytes between the
  beginning and the end that are shown. Before, it could be a few bytes off
  when a character was split at a cut.
- The documentation of the step switch now says what happens when the machine
  shares no session text at all: the answer is `504` `not_reachable`, not
  `409` `not_shared`.
