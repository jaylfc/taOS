### Fixed

- Native desktop, "Pair a new device": when the same device asks again, the window now just shows the new code. Before, it said "A newer request replaced the previous one." above the new code, which reads as if the code were the old one.
  - A request from another device says "This is a new request. The earlier one has ended."
  - Deny and Approve ignore presses for 0.8 s after the swap, so a click aimed at the earlier request cannot refuse or approve the new one.
