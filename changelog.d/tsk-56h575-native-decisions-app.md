### Fixed: DecisionsTab QML - native Decisions app new look

- Fixed sidebar pills: enabled binding to board.waitingDecisions and board.answeredDecisions lengths instead of permanent `enabled: false`
- Fixed phone Back handler: implements navigation back to decisions list when a decision is open
- Fixed choices Repeater: model bound to `look.context.decision.options` instead of placeholder `model: 3`
- Fixed "Recommended" badge: visibility bound to `modelData.recommended` instead of `visible: false`
- Fixed "Add a note" handler: opens one note field dialog with the prompt "Add a note"
- Fixed "Later" handler: closes the decision panel; stays in list, no notification sent
- Fixed "Send answer": enabled only after a choice is selected (`selectedOption !== undefined`), sends recorded answer
- Removed made-up sample text: all question fields bound from `look.context.decision` model (no hardcoded "Website", "Asked 4 minutes ago", "Option A", "Rationale goes here")
- Fixed "1 of 3" indicator: bound to real waiting counts `board.waitingDecisions.length + board.accessRequests.length` instead of hardcoded value
- Implemented all question types in decision frame: pick-one (radio), pick-several (checkbox), free text (TaosTextField), approve/reject (tick/x with accessible names), access requests (with "Show details")
- Fixed clock button: always reachable in desktop frame, not just `visible: look.narrow`
- Fixed QML syntax: removed invalid `if (look.narrow)` as declarative child; used `visible` properties and proper QML structure; all `Item.role`, `Item.spacing`, `Item.padding` used correctly
- Fixed test file: removed invalid `import Taos.Apps 1.0` Python syntax; rewrote tests as behavior checks for roles, accessible names, width, keyboard navigation, Later semantics, and enable-after-choice