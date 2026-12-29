### Changed

- **Activity has the new look.** A side column lists five sections, each with one
  live line: Now, Models, Jobs, Devices and Programs. Now shows one line per part
  of the controller (processor, memory, graphics cards, NPU, network, drives,
  temperatures) with a small chart, what is in memory, what is being worked on,
  and System health. A line with more to say opens from its name. On a phone or a
  narrow window it is a list, then a page with a Back button (Escape works too).
- Right-click or long press offers what a thing can do: show a model's or a
  device's activity, copy a name, address or id, restart AI services, refresh.
- Charts are kept only while the window is open: they start empty and fill one
  reading every two seconds. Each says now, average and peak to a screen reader.
- **Activity, why and how (tsk-nzbltj).** The web app now matches the native one:
  same five page names and order. Same routes and data as before, nothing to do on
  upgrade. The menus also open with the menu key; agents keep using the same
  routes (`/api/activity`, `/api/models/loaded`, `/api/scheduler/*`,
  `/api/cluster/workers`), the app adds none. On a phone, Now has no "In memory
  now" and "Working on" lists: Models and Jobs hold them.
- What a model is doing is said only as far as the controller tells: "Answering"
  while a request is seen running, else "last seen active 5 min ago". It never
  says idle, because the events carry no request number and old ones are dropped.
  The same model name on two backends is followed separately.
- **Activity, known limits.** A model asked for under another name (such as
  `default`), or running on another device, does not show "Answering" yet: the
  controller does not send which model or device was behind the request.
- **Activity, not in this change.** No chart history from before the window was
  opened, no controller uptime, no program count, no job titles.

### Fixed

- An open right-click menu closes when its window is minimised, in every app: it
  stayed on the desktop after its window had gone. Another window that is
  minimised, by an agent for example, leaves it open.
- Restarting AI services when none are installed now says there was nothing to
  restart, not that they were restarted. The dialog holds the focus, closes on
  Escape and gives the focus back.
- A device list or model list that could not be read is no longer shown as empty,
  and a later failed reading is said so while the last one stays on screen.
- An answer that arrives after a newer one no longer overwrites it.
- Activity no longer breaks when the controller could not read the network or the
  compressed swap; the line is left out.
- One cut-off answer (models, jobs) no longer costs the readings that did arrive.
  A model or device list that could not be read again says "Last read" in the side
  column, and the Models page and Now say the list may be out of date.
- "Show its model activity" on the controller's own row under Devices opens its
  events, not an empty list.
- A temperature of an NPU that has no line of its own stays in Temperatures, and
  that chart still rises above 100 degrees.
- Every line with a menu can be reached with Tab and shows the focus, so the menu
  key or Shift+F10 opens it. On a phone the rows of events, jobs and programs are
  at least 44 px high.
- The restart dialog keeps Tab inside while it is working, goes away with its
  window when that is minimised and comes back as it was (a running restart goes
  on), and gives the focus to the button that is there after a change of layout.
  Every dialog that uses the shared focus trap keeps Tab inside in the same way
  when it has nothing to press.
- The controller's readings show at once, also while the list of loaded models or
  the job scheduler does not answer. Such a read is given up after thirty seconds,
  said, and asked again.
- "Working on" keeps a job that is still running after newer jobs have pushed it
  out of the recent list. Jobs that could not be read again are said to be out of
  date, and the counts of a scheduler that is gone are taken away.
- "Show its activity" and a device's "Show its model activity" show that one
  thing: filters chosen before are cleared. The filter lists still narrow each
  other.
- After a touch that was cancelled, or a long press on a screen that sends no
  click for it, the next Enter is no longer lost.
