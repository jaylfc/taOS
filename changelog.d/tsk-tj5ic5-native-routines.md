### Added

- **Routines on the native desktop** (`my.taos.routines`, command `taos-routines`). The controller's
  routines could only be looked after in the web app. The app lists them in two groups, Next and
  Switched off, and says each schedule in words in this computer's time, with the next time it comes
  due. You can add one from a picker or from cron text, start from a preset, change, switch on or off
  and delete (after a question that names it). Desktop and full phone view, light and dark.
  Keyboard: Ctrl+N new, F5 or Ctrl+R read again, Escape back. Agents use the same operations
  (`routines.*`, listed in `native/apps/PARITY-routines.md`) and the deep links `--item <id>` and
  `--page new|preset:<id>|edit|delete`.
- `Client::routines()`, the `routines.*` operations of the C ABI and `Taos::Routines` in Qt.

- Known limits, all from the controller: only an administrator can see or change routines; only the
  commands the controller has built in are carried out, and it does not say which those are; there is
  no run history, last result or Run now; the agent of a routine cannot be changed after it is made.
