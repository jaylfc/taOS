### Added

- Native "New project" form now has an optional second step "Add elements".
  After filling in name, short name, and description, users can click "Add elements"
  to add one or more project elements (name, kind, slug).
  Elements are sent one after another after the project is created.
  Duplicate slugs get -2, -3 suffixes; empty slugs show an error.
  If the project creation is refused, no elements are sent.
  If an element fails, others are still sent and the form stays open with "Try again".
  On phone the step appears in the project sheet with touch targets at least 44 px.
