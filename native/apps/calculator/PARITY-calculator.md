# Parity: native Calculator

Sources of truth: the web app (`desktop/src/apps/CalculatorApp.tsx` on `dev`) and the case table
`tests/cases.json`, which the web Calculator carries as an identical copy. Both engines follow the same rules
(`src/calcmath.cpp` here, `desktop/src/apps/calculator/engine.ts` on the web).

| Web feature | Native | Notes |
| --- | --- | --- |
| Digits, decimal point | done | A second point in a number is ignored; a leading zero is replaced. |
| Add, subtract, multiply, divide | done | Multiply and divide first. A second operator replaces the first; minus after × or ÷ is a sign. |
| Plus or minus | done | Changes the sign of the number being typed, or of the result. |
| Percent | done | The whole calculation, or the result, divided by 100. |
| Delete last | done | After a result it clears; after an error it gives the calculation back. |
| Clear | done | |
| Equals | done | 12 significant digits; an exponent from 1e12 up and below 1e-6. |
| Divide by zero | done | "Cannot divide by zero". Too large a number: "Number too large". |
| Unfinished calculation | done | The display stays as it is. |

## Beside the web app

- History of this session, beside the keypad when the window is wide, one press away when narrow. It is not
  saved. Use, copy and remove a line; clear all.
- Keyboard: digits, `+ - * / x % . ,`, Enter or `=`, Backspace, Escape or Delete (clear), F9 (plus or minus),
  Ctrl+C, Ctrl+V. Space presses the key that has the focus.
- Paste takes a number or a calculation and says "Cannot paste that" for anything else.
- A result or an error is read once by a screen reader.
- For agents: `taos-calculator --paste "6*7" --keys "=" [--page history]`, also into a running window.
  Every key has a stable object name (`key_0` to `key_9`, `key_add`, `key_eq` and so on) and an accessible name.
