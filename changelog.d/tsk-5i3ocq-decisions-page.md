### Added

- Projects: the Decisions tab shows the decisions of the project you are in, open ones first, then answered, expired, replaced and withdrawn ones. Each shows who asked, when, the answer in words and the notes. You can filter by state, search, and refresh
- "Answer in Decisions" on an open decision starts the Decisions app on its open questions. If the app cannot be started, a plain sentence says so
- On a phone the tab is one column, and a decision opens as its own page with a way back
- Keyboard: Up and Down move through the list and keep the row in view, Enter or Space opens a decision, Esc closes it. A refresh keeps your place and the focus
- When a refresh fails, the decisions already shown stay, with one line saying they are the last list. With nothing to show, the page says what happened and offers Try again
- Agents read the same record with `GET /api/decisions?project_id=<id>&limit=200`
- Known limit: the tab only shows decisions, answering is done in the Decisions app, and at most the first 200 are loaded. A notice says when that limit is reached
