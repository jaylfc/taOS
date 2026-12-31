### Changed

- The phone checks your PIN by itself as soon as its last digit is typed: no Unlock button any more. The phone learns the
  length at your first unlock and keeps only that number, never the PIN. After changing to a PIN of another length the
  button shows up again until the new length is known.

### Fixed

- Closing the last app in the phone's list of open apps now goes to the home page. A black, empty page stayed before.
- Flatpak apps start and all pictures show in the phone's session. The login gave every program an extra right with which
  their sandbox refuses to run; the session now gives it up at its start.
- Pressing "Pair" twice on a Bluetooth device no longer closes the question for the code.
