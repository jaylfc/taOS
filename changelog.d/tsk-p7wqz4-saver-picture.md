### Added

- **Screensaver picture for the taOS desktop: the engine.** `native/scene/lib` draws the screensaver with OpenGL from
  the shared scene core, on its own clock of at most 30 frames a second, so a fast monitor does not make the PC work
  harder. When the PC is busy it takes one step down (less glow, half size, fewer frames) and comes back after five
  quiet minutes. With KDE's animations switched off it holds still and fades slowly to a new place every 30 seconds.
  Known limit: with some 200 agents and services the core is too slow for 30 frames a second while several events are
  in flight.
