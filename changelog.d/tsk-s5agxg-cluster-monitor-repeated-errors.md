### Fixed

- **An error that keeps coming back in the cluster monitor no longer hangs the controller.** The monitor checks every 5 seconds which machines are still there. When a check failed before its first wait, it started again at once, over and over, and taOS stopped answering. It now waits the same 5 seconds after a failed check. The log shows such an error in full the first time and as one line after that, until a check works again.
