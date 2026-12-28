### Added

- AI limits, controller side: taOS can keep and show how much of each AI plan is left, so that a
  person can see it before a plan stops their work. Off by default.
  - Read it at `GET /api/ai-limits` (your own plans only): each plan with its name, the percentage
    left, which window (5 hours or week) is the tightest, when it resets, when the value was first
    seen, and both windows. Agents cannot read it.
  - Switch it with `PUT /api/ai-limits/switch` and `{"on": true}` or `{"on": false}` as a signed-in
    person. Switching off removes the stored numbers at once.
  - Only numbers are kept: tool, window, percentage used, reset time. No sign-in token, account,
    path or model, and nothing is sent to the maker of any tool.
  - Two machines on the same plan show once; a window whose reset has passed is not shown rather
    than shown with its old number.
  - Several readings of one window, from one machine or more, show the highest use and last until
    the newest of their reset times, whatever order they arrive in. A session still reporting last
    week's numbers adds nothing. A reading whose reset has passed no longer counts while another
    of that window is still running.
  - Upgrading needs nothing from you: two new tables are added to the coding sessions database at
    start. A collector from before this update keeps working unchanged, and the new field can never
    make taOS refuse a session list. Rolling back leaves the two tables unused.
  - Not there yet: the collector does not read or send the numbers in this change, and there is no
    switch in Settings or ring in the dock. Known limits: two accounts of one tool on one machine
    show as one plan, and so do two accounts whose weeks reset within 5 minutes of each other.
