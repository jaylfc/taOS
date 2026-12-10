### Fixed

- Bridge final replies are now idempotent across retries: the reply id is recorded in the message metadata at write time, and a retried final reply POST whose first attempt failed after the row committed finalizes the existing row instead of inserting a duplicate message.
