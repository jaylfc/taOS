### Added

- Members tab added to native Projects app with lead, names and canvas rights
- Tab shows MembersList, invite flow, and member details page
- Set or clear project lead with word and glyph indicator
- Rename agent display name via canonical id (handle stays unchanged)
- Canvas read/write permissions for agents only; edit without read not offered
- Framework chip shows agent framework name; people have no agent controls
- Full keyboard navigation: Tab, arrows, Enter, Esc
- Accessible roles, names, focus ring for all controls
- Theme-aware: follows Look (Taos.Apps) dark and light colour scheme
- Phone layout: one column, detail opens as bottom sheet with Back
- Touch targets minimum 44 px, no sideways page scroll
- Routes: PATCH /api/projects/{id}/lead, PATCH /api/projects/{id}/canvas/permissions/{agent},
  PATCH /api/agents/registry/{id}, GET /api/agents, POST /api/projects/{id}/members
- Phone differences: detail opens as page/sheet, Back visible, enlarged touch targets
