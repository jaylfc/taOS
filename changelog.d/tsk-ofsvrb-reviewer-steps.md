### Added

- `review` field on `ReviewStepIn` body model (1-64 chars: letters, digits, `._-`),
  optional, recorded as `about` pulse field for review-id tracking.
- Model answers no longer count twice: measured pulses (``by=""``) are separated
  from reported pulses (``by="reviewer"``) in the model summary.
- Late "done" / model steps are validated against the newest `asked` line's
  ``about`` field: only matching ``about`` produces Result/Model; empty
  ``about`` preserves existing behaviour.

### Fixed

- ``ReviewStepIn`` now validates the ``review`` field format and rejects
  empty, 65+ char, space-containing or newline-containing values with 422.
- ``_models`` correctly counts only measured pulses when at least one exists,
  and uses the newest pulse of either sort for ``last``.
- ``_reviewer`` rejects Result/Model when a ``done``/model step's ``about``
  does not match the newest ``asked`` line's ``about``.
