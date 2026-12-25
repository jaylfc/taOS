### Added
- Projects Lists tab: edit an entry in place. F2, Enter, a double click or the pencil opens the editor; Enter saves and Esc cancels. The editor holds the text, the status (new, seen, actioned, discuss as a word), the category, and the original text when it differs. A change shows at once; when the controller refuses it, the old words come back and one plain line says so.
- Projects Lists tab: rename a list the same way. F2 or a double click on the list in the rail opens the rename editor; Enter saves, Esc cancels, and a refused rename puts the old name back.
- Projects Lists tab: the status is set from the chip on the row (open it, pick a word), and the category chip offers the categories the list already uses plus "No category". Picking one writes the whole entry through the engine, which shows it at once and rolls back when refused.
- Projects Lists tab: when the edited text differs from the original, the row offers "Show original" and reveals the first words, with "Hide original" to close them. An entry that has never been edited shows no such button.

### Fixed
- EntryRow.qml: category chip sentinel "No category" now uses a plain string instead of qsTr(), so it is re-evaluated on language change.
- EntryDetails.qml: fixed binding loop between draftCategory and categoryField.text that caused the category field to be empty and saved an empty category.
- EntryRow.qml: resolved Enter key conflict - the done checkbox now has Enter access via Keys.onEnterPressed, allowing keyboard users to tick entries without the row stealing focus.

- Agent path: `PATCH /api/projects/{id}/lists/{list}/entries/{entry}` with `{"text"?, "status"?, "category"?}` edits one entry and returns the updated row, and `PATCH /api/projects/{id}/lists/{list}` with `{"title": "..."}` renames a list. These routes already existed; this card only adds the native editor and the manual note. The routes take a session owner/admin or an approved external agent JWT holding the `project_lists` scope bound to the project; a token without that scope or bound to another project gets a 404. No scope is added here.

- Desktop and phone: the editor is a dialog on a wide window and a bottom sheet on a phone with Back/Esc to cancel; every control is reachable by Tab with a visible focus ring, and a status or category is a word, never colour alone.

- Known limits: the entry order (reorder) is still not in the native tab, and the fake controller is what the tests drive; the real routes are unchanged by this card.