### Fixed

- Removing an account now also removes its paired phones and screens and its browser alert subscriptions, and ends its casts. A phone, screen, browser or cast that was being added at that same moment is refused, so no working key is left behind for an account that no longer exists. When the account cannot be looked up at that moment, only the new item is taken back and the answer is to try again; devices, alerts and casts the person already has stay. A browser that signs up for alerts again at such a moment keeps its earlier, working sign-up.
- A phone or screen whose pairing was approved, but whose entry was gone before it got its key, is now told that the pairing was refused. Before, it was told "accepted" without a key and kept waiting.
