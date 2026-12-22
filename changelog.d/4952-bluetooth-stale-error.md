### Fixed

- **"Could not connect" no longer stays after the device connected.** In the sound and network menus and in
  Settings, pairing earbuds or a speaker could leave a message saying it could not be reached while it was already
  connected and playing. A failed Connect now keeps the row on "Working…" for about 2.5 seconds and looks again:
  if the device is connected there is no message, and you get the usual "Connected to" announcement. A message
  that is already showing goes as soon as that device connects. "Already connected" is no longer reported as an
  error. A real failure is still shown, and messages about other devices stay.
- The same for Wi-Fi: a "Could not connect" message goes when NetworkManager joins that network after all. And the
  sound menu's "not ready to play sound yet" goes once the device can play.
- **A close button on the error notes** in the sound, network, display and plugin sections of the bar menus,
  reachable with Tab and named "Dismiss" for screen readers. Clicking the note still works. Agents can use the
  same button through the accessibility tree.
- **Upgrade:** nothing to set up; takes effect when the bar and Settings are next started.
