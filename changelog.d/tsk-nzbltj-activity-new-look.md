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

### Fixed

- Restarting AI services when none are installed now says there was nothing to
  restart, not that they were restarted. The dialog holds the focus, closes on
  Escape and gives the focus back.
- A device list or model list that could not be read is no longer shown as empty,
  and a later failed reading is said so while the last one stays on screen.
- An answer that arrives after a newer one no longer overwrites it.
