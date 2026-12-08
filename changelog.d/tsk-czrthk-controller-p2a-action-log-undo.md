### Added

- Controller P2a (security): decision action log, 10-second delayed commit for
  high-risk grants, and Undo/Revoke inverse engine. Approvals are recorded
  (who, when, device, decision_id, risk_tier, grants created; no raw secrets)
  and mapped to inverse operations. High-risk approvals (agent auth, scope
  grants, shell or execution gates) commit on a 10-second delay that Undo can
  cancel; low-risk approvals commit immediately. Undo/Revoke transition a
  decision to `reverted`, append an audit note, run the inverse, and report
  `already_exercised`. Irreversible decisions return 409; undo/revoke are
  owner-session-only (agent and device bearers get 403). New endpoints:
  `POST /api/decisions/{id}/undo`, `POST /api/decisions/{id}/revoke`,
  `GET /api/decisions/{id}/action-log`.
