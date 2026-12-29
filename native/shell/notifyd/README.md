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

A decision's toast has no time limit. It leaves every surface of this computer (pill, toast, unread bell row) once the
decision is answered or withdrawn anywhere, and each shown decision is read again after a reconnect. See "Controller
feed" in [the shell README](../README.md).

## How `taos-toasts` shows it

- The button that opens the field says "Note" on a question and "Reply" on a message.
- A question's field has no Send button and takes the whole width. The tick and the cross stay visible and answer it.
- Enter in the field keeps the note and moves the focus to the tick. A second press of Enter gives the answer;
  holding Enter down does not.
- When the controller refuses the answer, the question shows again with the field open and the note in it. It does
  not take the keyboard by itself; a press on the field does.
- A message sends its text with Send or Enter, and its field closes.
