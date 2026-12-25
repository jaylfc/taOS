// SPDX-License-Identifier: AGPL-3.0-or-later
### Added

- Element grid on project Overview tab: shows cards per element with name, kind, owner, open and total cards, and last change. Kinds: generic, code, website, design, docs, marketing, business; unknown kind reads as Element.
- New element dialog: add element with name, short name, kind, owner (project member or nobody), description. Refusal shown in controller's words.
- Elements C++ engine: manages project elements (GET/POST/PATCH/DELETE /api/projects/{id}/elements), with projectId, state, generation counter, setClient for tests, errorWords.
- Element tests: create_sends_the_kind_and_owner, a_refusal_keeps_the_form, counts_are_shown_and_unknown_is_unknown, archive_only_after_confirm.
- Fake routes for elements: GET, POST, PATCH and archive under /api/projects/<id>/elements. handle() returns False for every other path.
- Agent can list elements via GET /api/projects/{id}/elements; mutation routes refuse agent tokens.
- Projects without elements show one quiet line with Add, not a large empty box.
