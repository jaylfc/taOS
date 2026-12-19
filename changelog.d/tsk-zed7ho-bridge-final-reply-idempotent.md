### Fixed
- Bridge final reply idempotency: a retried final POST with the same id no longer creates duplicate chat messages when the handler fails after send_message commits.
