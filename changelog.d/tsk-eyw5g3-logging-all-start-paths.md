### Fixed

- The controller's log holds taOS's own information lines again, with time, level and name. On a normal start only
  warnings and errors were recorded, so the log said little about what taOS had done.
- `TAOS_LOG_LEVEL` works on every kind of start. An unknown value is named in the log and INFO is used.

### Security

- Message texts, push addresses, session contents and download addresses are no longer written to the logs of the
  controller and the agents; their length or number stands there. The libraries that log full addresses,
  sign-in headers or database values stay quiet, also at DEBUG.
