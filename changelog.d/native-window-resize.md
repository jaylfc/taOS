### Fixed

- Native desktop: the windows of taOS apps can be resized again. They draw their own title bar, so the window engine gave them no frame and there was no edge to drag.
  - Drag any of the four edges or four corners; the pointer shows the direction. A window stops at the app's smallest size.
  - Scroll bars, the title bar buttons and buttons near an edge keep working, and the title bar still moves the window.
  - No resize edges when a window is maximised or full screen, or on the phone.
  - Ships in `libtaosqt` (the apps part of an update); nothing changes in the window bridge, environment or component list. Restart an open app to get it.
