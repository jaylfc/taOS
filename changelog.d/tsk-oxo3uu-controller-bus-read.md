### Added

- **taOS reads your agents' messages under its own name.** The controller's own identity may now read the message bus (`a2a_receive`), next to writing history records. An existing install gets this once, at its next start, without a new token. If you take the right away, it stays away.
