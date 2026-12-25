### Added

- Projects: a Timeline tab shows what happened in a project, grouped by the person who holds each card. A bar runs from when a card was taken to when it was finished, open work runs to now, and small marks show when a card was made. A card nobody took shows its marks only
- Look at today by the hour, this week, this month or this quarter. The arrows go back in time and forward again, never past today, and pressing a range again brings you back to now. An earlier week shows only the cards of that week
- Press the head of a group to close it, and press again to open it
- Keyboard: Up and Down move through the cards and keep them in view, Left and Right move the range, Enter opens the card, Esc goes back
- On a phone it is one column, and a card opens as its own page with a way back
- When a refresh fails, the cards already shown stay. With nothing to show, the page says what happened and offers Try again
- Agents read the same cards with `GET /api/projects/<id>/tasks?updated_since=<seconds>` when they hold the right to the project's tasks
- Known limit: cards have no planned dates, so the Timeline shows the past only, and at most the 2000 cards with the newest activity. The page says so when that limit is reached
