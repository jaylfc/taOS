### Changed

- **Activity (native desktop and phone app) has a new look.** A side column lists Now, Models, Jobs,
  Devices and Programs, each with a live line. Now shows one line per part of the controller
  (processor with a bar per core, memory, each graphics card, NPU, network, drives, temperatures)
  with a chart and a large figure, then what is in memory and what is being worked on. Models, Jobs,
  Devices and Programs are full pages with the same fields and actions as before. A part the
  controller does not report is left out, never shown as zero.
- **Why:** the old page was a wall of equal cards; the new one reads from top to bottom, with the
  figure you came for large and the detail one press away. Code: `native/apps/activity/`.
- **For agents and assistive tools:** every section, line, button and row has a stable objectName
  (for example `side_models`, `meter_cpu`, `restartButton`, `row_jobs`) and an accessible name.
  No controller route was added or changed.
- **Window width:** the one-column phone layout now starts below 720 px (it was 640 px), the same
  as the other apps.
- **On a phone** the meters are cards and the four sections are rows that open with Back.
- **How to use it:** press a line that has an arrow beside its name (or Tab to it and press Enter) for
  the finer figures; on the core bars, tap one or use Left and Right. Restart AI services (admins)
  and Refresh are beside the controller's name, or under the More button on a phone. Esc goes back
  on a phone, Ctrl+R or F5 refreshes.
- Network speed is now shown in bits per second (Mbit/s). Drive rates stay in bytes per second.
- Upgrade: nothing to do; the desktop update brings it.
- Known limitations: time since the controller started, jobs waiting for a slot and the total number
  of programs are not shown because the controller does not report them.
