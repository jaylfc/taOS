### Fixed

- **Updating works again on every install.** The helper that renders inside Blender could only be loaded by Blender itself. The check that loads every part of taOS before the restart stopped there, so the update was refused with "Dependency install failed" and the old version kept running. The helper now loads everywhere, and a test runs the same check for every change.
