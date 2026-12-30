### Added

- **Image Edit removes backgrounds**: the taOS image-edit service (#4491 part 3, first PR) gains a background-removal endpoint powered by U2-Net on ONNX Runtime (CPU), and the Images Studio remove-background tool now prefers it over IOPaint whenever the service has its weights on disk. An install whose image-edit service is older, or an IOPaint-only install, keeps working exactly as before. Models in the service now load on first use and are unloaded again after five quiet minutes, so a small host does not hold every model's memory at once.
