### Fixed

- Native desktop: clicking a pairing request or a decision in Notifications now opens Decisions at that item. Before, the row only said "Opening decisions" (nothing started it), and a pairing request had no destination at all.
  - Decisions scrolls to the card and puts a highlight ring on it. Focus goes to the card, never to Approve, so pressing Return cannot approve by accident.
  - A Decisions window that is already open is brought forward (through `taos-window focus`) and goes to the item too.
  - For agents and scripts: `taos-decisions --item=<decision id>` and `taos-decisions --kind=device_pairing`, on a first or a second launch.
  - Needs the new `taos-notifications`, `taos-decisions` and `libtaosqt` (the apps part of an update); no change to the window bridge, environment or component list.
  - Other notification kinds (updates, store, cluster and so on) still only say "Opening ..." and do not start their app yet.
  - A click on the pop-up (toast) of a pairing or access request opens Decisions at that item too, not the Notifications list. This part is in `taos-notifyd`.
