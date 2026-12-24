### Fixed
- System sounds > Sound switches ('respect Do Not Disturb' and 'allow on lock screen') now work: the `setProbes()` method is called from `bar/src/main.cpp` with DND read from `ToastSettings` and lock state from `LockWatch`, so a key press no longer waits for D-Bus to determine the quiet reason.
- Do Not Disturb state is read through the `ToastSettings` class (`native/shell/toasts/src/toastsettings.cpp`) which watches the toast config file live, so changes count immediately without re-parsing the file.
- Sound CLI (`soundcli.cpp`) now sets the same probes on its own `SoundEngine`, so the DND and lock screen rules apply consistently whether run through the bar or standalone.
