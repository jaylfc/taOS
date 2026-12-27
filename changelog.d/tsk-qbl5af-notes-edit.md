### Added

- Projects, Notes (desktop app): text you have not saved is no longer lost. Opening another note, starting a new one, going back, changing project or closing the window first asks whether to save it, throw it away or stay. After changing project you can also keep it for later: it waits in its project until you come back. "Unsaved changes" shows in the form, and Ctrl+S saves. On a phone the question is a sheet at the bottom with large buttons.
- Projects, Notes (desktop app): when you are signed out while writing, also when the session ends by itself, your text waits until you sign in again, as long as the Projects window stays open. Nobody else who signs in sees it, and it is never written to disk.
- Projects, Notes (desktop app): when a note was changed somewhere else while you were writing, the form shows the whole other version under your own text and saves nothing until you choose "Use theirs" or "Keep mine". When the note was deleted somewhere else, your text stays and can be saved as a new note. Known limit: a change made in the moment between the check and the save is not noticed.
- Projects, Notes, for agents: when an agent changes a note through the API while a person is writing in it, the person sees both versions and chooses. The agent manual says how an agent does the same: read the note, compare `updated_at`, then send the change.

### Changed

- Projects, Notes (desktop app): when saving fails, the text stays in the form, the reason is given in plain words and the button says "Try again".
- Projects, Notes (desktop app): the first line under a note's title in the list shows plain words without Markdown marks.
