### Added

- Native desktop: icons on the desktop. The KWin session now shows Home, Trash and everything in your `~/Desktop` folder over the wallpaper, in a tidy grid that starts at the top right (as on a Mac), with your windows always above them. It is a new shell component, `taos-desktop-icons`, started with the rest of the shell.
  - **Open, select, move.** Double click (or Enter) opens a file with its usual app, a folder in the file manager, and the Trash in the file manager's Trash view. Click selects; Ctrl+click adds to the selection, Shift+click selects a range, and dragging on empty space draws a selection box. The arrow keys move the selection and typing the first letters of a name jumps to it. Drag an icon to any free spot and it stays there (positions are remembered per screen); drop it on a folder, Home or the Trash to move it there, and the target lights up while it can take the drop.
  - **Rename in place.** F2, the menu, or a slow second click on the name opens a small field over the label with the name selected but not its extension. Enter or clicking elsewhere keeps the new name, Escape cancels. A name that already exists, or one with a slash, is refused with the reason shown under the field, and the field stays open so you can fix it.
  - **The rich context menu.** Right click on the desktop: New folder, Paste (greyed out with "The clipboard has no files" when there is nothing to paste), Arrange by (Name, Kind, Date modified, None, plus a Keep arranged switch), Icon size (Small, Medium, Large), a Show desktop icons switch, Change wallpaper and Display settings. Right click on a file: Open (naming the app it will use), Open with (the apps that handle that kind of file), Rename, Copy, Move to Trash and Properties. Right click on the Trash: Open and Empty Trash, which asks you to confirm in the row itself. Every row has its keyboard shortcut beside it, and the menu works fully from the keyboard (arrows, Enter, Escape, Menu key or Shift+F10 to open it).
  - **Keyboard shortcuts on the desktop.** Enter opens, Alt+Enter shows Properties, Delete moves to the Trash, F2 renames, Ctrl+A selects all, Ctrl+C copies (paste in the file manager), Ctrl+V pastes files copied in the file manager, Ctrl+Shift+N makes a new folder and starts renaming it.
  - **Properties.** A small card with the item's icon, name, kind, size, where it is and when it was last modified.
  - **Pictures show as pictures.** An image on the desktop shows a small framed thumbnail instead of a generic icon.
  - **Turning it off.** "Show desktop icons" in the menu hides the icons but keeps the menu on right click. `taos-desktop-icons disable` takes the whole desktop layer away (and `enable` brings it back), which the Overview desktop mode can use.
  - **Settings** live in `~/.config/taos/desktop-icons.json` and apply as soon as the file changes: icon size, sort order, keep arranged, single or double click to open, which corner the grid starts in, label style, and whether Home and Trash are shown.
  - **For agents and scripts.** Everything a person can do has a command: `taos-desktop-icons list`, `open`, `rename`, `trash`, `new-folder`, `arrange`, `show`, `hide`, `enable`, `disable`, `get`, `set`, `menu` (the same rows a person sees, with ids and why a row is disabled), `run <row-id>`, and on-screen verbs `select`, `menu-open`, `rename-begin` and `properties`. Refusals exit 1 with the reason; usage errors exit 2.
  - Accessibility: every icon and menu row has a name and role for screen readers, the focus ring appears while you use the keyboard, and refusals are announced.

### How to update and roll back

- `install-desktop.sh` installs `taos-desktop-icons` into `/opt/taos/shell/bin` when the shell build has it, and the KWin session profile (`native/kwin/profiles/desktop/shell.env`) adds it to `TAOS_SHELL_COMPONENTS`. The installer's rollback script covers the binary like every other shell piece.
- To stop it without uninstalling: `taos-desktop-icons disable`, or remove `taos-desktop-icons` from `TAOS_SHELL_COMPONENTS` and run `taos-shell-session stop taos-desktop-icons`.

### Known limitations

- Only your main screen shows icons; other screens still open the desktop menu on right click.
- Not yet: removable drives on the desktop, dragging files to and from other apps, "Open with another app...", a full Properties window, moving icons with Ctrl+arrow keys, a touch layout, and rows for these options in Settings.
- KWin's Show Desktop (not bound to a shortcut in taOS) also hides the icons.
