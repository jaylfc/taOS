### Fixed

- A paired device can no longer be given another person's agent picture by an
  agent of the same name.
- Deleting an account can be repeated when removing its coding sessions fails:
  the account now goes last. Accounts are deleted one at a time, so a refused
  deletion changes nothing.
- An agent with a long name keeps its own picture on a device when another
  agent's name is shortened to the same text.
- A slow coding session list no longer holds back agent updates on a device.
- A blocked or removed device can no longer be given a right.
- A controller with several network cards takes the same name on each card of
  one network, and checks for another controller's name on networks that only
  look alike by their address ranges.
