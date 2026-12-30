### Changed

- **Calculator has the new look** on desktop and phone: large filled keys, a display that shows the calculation
  above its result, and a History column beside the keypad (on a phone and in a narrow window it is a page of its
  own, opened with the History button, with a way back). It behaves like the native taOS Calculator, key for key.
- **Results read cleanly.** 0.1 + 0.2 shows 0.3. Multiply and divide are worked out first. Dividing by zero says
  "Cannot divide by zero" instead of "Error" or "Infinity"; a calculation that is not finished stays as it is.
  Numbers are shown to 12 significant digits, with an exponent for very large and very small ones.
- **Plus or minus** now changes the number you are typing (or the result), not the sign at the start of the whole
  calculation. **Percent** after a result divides that result by 100. A second operator replaces the first.

### Added

- History of this window: press a line to use its result; right click or long press to copy or remove it; clear
  all. It is not saved.
- Keyboard: digits, `+ - * / x % . ,`, Enter or `=`, Backspace, Escape or Delete, F9, Ctrl+C and Ctrl+V. Paste
  takes a number or a calculation and says "Cannot paste that" for anything else.
- Every key has a spoken name ("Clear", "Multiply", "Delete last") and a result is read once by a screen reader.
- Not there yet: scientific mode, unit conversion, saved history.
