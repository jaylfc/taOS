# notifyd

`taos-notifyd` bridges controller notifications and chat events into the
native toast surface.

## Decision toasts

For pending `approve_deny` decisions (except session-only kinds such as
device pairing), notifyd shows Approve/Deny actions and an inline reply
field.

- Clicking Approve/Deny sends the selected value to
  `POST /api/decisions/{id}/answer`.
- Typing a note and then clicking Approve/Deny sends one answer request with
  both `value` and `note`.
- Typing text alone never answers a decision. The note is optional; the
  selected value is required.
- Decisions whose full question does not fit the toast body are shown without
  action buttons and open the Decisions app instead.
