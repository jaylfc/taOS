### Added

- Grid view added to Projects Files tab: thumbnails for png, jpg, webp and gif under 10 MB; glyph for other files
- List or grid switch remembered per project
- Thumbnails load only for visible tiles, two at a time, into a bounded cache emptied at sign-out
- Arrow keys move in two directions (left/right/up/down); selection survives the switch between list and grid; Enter opens as in list view
- Project trash not included: unified Trash (tsk-6446tp) covers it for native and web
- Phone: one column layout, detail page or bottom sheet with Back, touch targets at least 44 px, no sideways page scroll
- Theme: all colours, radii and type sizes from Look (Taos.Apps), follows system dark/light theme
- Accessibility: stable objectName, Accessible.role and Accessible.name on every control; focus ring announces state; state never colour alone
- States: loading (Skeleton), empty (EmptyState with clear action), refused, offline or error (Try again); unknown shown as unknown, never zero
- Plain words labels, no raw JSON, no ids as labels
- No work done while active is false
