### Fixed

- **An update now goes through while the monitor is asleep.** The wallpaper program waited for an answer about the
  monitor that never comes when no monitor is on. The update took that for a fault and put the old version back. The
  wallpaper now starts at once, sized for the last monitor it saw, and is there when the monitor wakes.
