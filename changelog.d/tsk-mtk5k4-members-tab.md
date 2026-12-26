### Added
- Members tab with lead, names and canvas rights for project agents and people
- Set or clear the project lead via PATCH /api/projects/{id}/lead
- Rename agent by canonical id (member id may be a legacy handle); handle stays unchanged
- Canvas read/edit permissions via PATCH /api/projects/{id}/canvas/permissions/{agent}
- Framework chip with readable name for agents
- Details open as a page (desktop) or bottom sheet (phone) with Back control
- Keyboard: Tab reaches everything, arrows move in lists, Enter opens, Esc closes
- parity with web: members list, invite flow, member details, lead selector, rename, canvas rights
- Routes: GET /api/agents, GET /api/agents/registry, PATCH /api/agents/registry/{id},
    PATCH /api/projects/{id}/lead, PATCH /api/projects/{id}/canvas/permissions/{agent},
    GET /api/projects/{id}/members, POST /api/projects/{id}/members
- Agent tokens are refused on all project routes; tab disables agent-only controls for non-owner/admin
- Phone: one-column layout, detail opens as page with Back, touch targets ≥44 px, no sideways scroll
- Framework chip, rename control, and canvas toggles hidden for people (member_kind="human")
- One lead per project; setting a new lead atomically clears the previous one

### Fixed
- MembersTab.qml: Lead/Clear lead buttons now call `admin.setLead()`/`admin.clearLead()` instead of undefined `root.setLead()`/`root.clearLead()`, fixing TypeError and ensuring PATCH goes out
- membersadmin.cpp: Member id now also inserted into `m_byMember` lookup path by registry canonical_id and handle, so members known by legacy handle are not dropped from the tab
- fake_members_admin.py: Registry GET now returns `{"items": list(REGISTRY)}` instead of bare list, so canonicalId/framework/displayName parse correctly and `rename_uses_the_canonical_id` test passes
- MemberDetails.qml: Canvas read-toggle now also clears edit when read is turned off, preventing UI desync where edit checkbox stays on while read is off