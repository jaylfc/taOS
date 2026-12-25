### Added

- **Screensaver picture for the taOS desktop: the engine.** `native/scene/lib` draws the screensaver with OpenGL from
  the shared scene core, on its own clock of at most 30 frames a second, so a fast monitor does not make the PC work
  harder. When the PC is busy it takes one step down (less glow, half size, fewer frames) and comes back after five
  quiet minutes. With KDE's animations switched off it holds still and fades slowly to a new place every 30 seconds.
  Known limit: with some 200 agents and services the core is too slow for 30 frames a second while several events are
  in flight.
- **Screensaver picture: what it looks like.** On a true black ground: dust in depth and a slowly turning web of
  small pale points and thin lines, with a pale spark now and then. Nothing stands still and nothing is written on
  the screen, so an OLED panel is not marked. Shapes stay round on wide, tall and ordinary screens. When activity
  data is connected later, each agent is a glowing ball in its own colour, services are rings with three dots, and
  real events run between them as comets; until then no agent is shown.
- **Screensaver: agents and services are scattered over the screen.** They no longer sit on an oval and a row. Each
  keeps its place while others come and go, they stay apart and clear of the clock and card corners, and they roam
  slowly together so nothing rests on an OLED panel.
