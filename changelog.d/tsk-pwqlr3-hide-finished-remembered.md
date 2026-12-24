### Fixed
- Native Projects board: the **Hide finished** choice is now remembered per project, in `hide-finished.ini` beside the remembered tabs, and read when a project is opened. **Clear** saves "off". `--hide-finished` turns it on for that start only and is not saved.
- With Hide finished on, `doneCount` and the Done column's cards stay as they are without the switch; only the views leave the column out, and the other filters still narrow every column.
- When a card goes to Done while Hide finished is on, the keyboard cursor and the selection move to the next visible card instead of staying on the hidden one.
- The "Hide finished" chip in the phone filter sheet is as wide as its text, like the other chips.
- Phone layout: the pager and the lane delegate have their old indentation again.
