### Added

- One shared "are you sure?" window for the native apps (`ConfirmSheet`). On a wide window it stands in the middle, on a narrow one it comes from the bottom edge over the full width.
  - For something that cannot be undone the keyboard starts on Cancel. Tab stays inside, Escape, Cancel and a press outside say no, and the keyboard goes back to the button that opened it. A held Enter never answers.
  - It stays open after a yes until the app is done: meanwhile it says "Working..." and nothing can be pressed. When it failed, the reason stands in the window, is read out by a screen reader, and you can try again.
  - A long text scrolls and the buttons stay in view.
