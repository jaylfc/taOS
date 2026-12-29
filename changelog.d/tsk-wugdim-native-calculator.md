### Added

- **Calculator, native app.** Open "Calculator" from the launcher (`taos-calculator`). It does the four
  operations with multiply and divide first, percent, plus or minus and delete, and shows 0.1 + 0.2 as 0.3.
  Dividing by zero says "Cannot divide by zero". It needs no sign-in and no controller.
- **History.** Every sum since the window was opened, beside the keypad on a wide window and behind the history
  button on a phone. Press a line to use its result; right click or long press to copy or remove it. History is
  not saved.
- **Keyboard and agents.** Digits and operators, Enter, Escape, Backspace, F9, Ctrl+C and Ctrl+V. Paste takes a
  number or a calculation only. Scripts and agents can start it with `--paste`, `--keys` and `--page history`;
  every key has a stable name and reads correctly to a screen reader.
- Not there yet: scientific mode, unit conversion, saved history.
