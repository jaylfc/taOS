### Fixed
- The status bar, dock, frame, launcher and overview no longer fail to compile against a LayerShellQt older than 6.6. Their calls to Window::setScreen and Window::setDesiredSize (added in LayerShellQt 6.6) are now guarded by a CMake compile probe, so the shell builds against the distribution 6.3.x LayerShellQt as well as the 6.6 the CI pins; on 6.6 the behaviour is unchanged.
