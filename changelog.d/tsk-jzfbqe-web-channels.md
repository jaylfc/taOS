### Added

- Channels: a channel can be switched off and on, and its settings can be changed. Until now it could only be added and deleted.
- Channels: a token is typed once into a hidden field and kept in Secrets, or you choose one that is saved there already. An administrator does this; other people see what they cannot set.

### Changed

- Channels has the new look, on the desktop and on a phone. Channels stand under the agent they reach, and each one says what is known about it: on, off, not running, or not known.
- Adding a channel an agent has already says first that it replaces what is saved.
- When the list cannot be read the app says so and lets you try again. It showed an empty list before.

### Fixed

- Channels showed tokens and webhook addresses in full, in the list as well. They are never shown now.
- The form asked for a token but saved what was typed as the name of a secret, so the token stood readable in the settings of the channel. Open such a channel, choose Change and type the token again.
