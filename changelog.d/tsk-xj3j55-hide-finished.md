### Added
- **Hide finished** filter on the Projects board (native). A new "Hide finished" switch in the filter panel (desktop) and filter sheet (phone) removes closed cards from all views:
  - Kanban: the Done column disappears; Ready and In progress expand to fill the width.
  - Lanes: the Done header and all lane Done columns disappear.
  - Phone: the Done segment is dropped from the segmented control and pager; the chosen segment stays visible.
- The filter is counted in the active filters badge and cleared by the **Clear** button.
- Launch flag `--hide-finished` sets the filter at startup.
- The choice is remembered per project and persists across restarts (fixed in tsk-pwqlr3; the first version did not save it).
- Agent launch path: `taos-projects --project <id> --hide-finished` (the controller does not yet support a server-side `hide_finished` query parameter; filtering is client-side).
- Parity with the web board's `hideClosed` filter (desktop/src/apps/ProjectsApp/board/boardFiltering.ts).
