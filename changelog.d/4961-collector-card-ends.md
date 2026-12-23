### Fixed

- Only the person a coding sessions request is addressed to can answer it;
  another admin gets "not found".
- A second Allow on an approved request no longer says it expired. A request or
  pairing card that runs out is taken away even if the first try fails, or the
  controller was off when it ran out.
- A coding sessions credential that could not be made can be collected again.
  Asking twice at once leaves one open card.
- The machine list keeps a removed machine gone, and says when it cannot load.
- The collector no longer stops reporting when tuiui closes its output, sends an
  event it does not know, or sends a row it cannot read.
- Removing a machine also holds while it is collecting a new credential. A
  collection or an Allow that fails part way is tried again, and cards and
  notifications that could not be cleared are cleared later.
- The machine list keeps online and offline up to date while open. A second tuiui
  instance that is listing again no longer pauses the others, a session in a
  listing that cannot be read stays as "unknown", and a late save no longer
  changes the rights shown after switching devices.
