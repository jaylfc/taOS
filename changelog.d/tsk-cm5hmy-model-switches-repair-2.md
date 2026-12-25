### Fixed

- The model-use repair is complete: a coding answer is clamped to the current
  clock before its write, so a replayed or back-dated answer cannot defeat the
  one-write-per-minute cap or fall outside the 30-day window; two models that
  still share a name show their id instead of a repeat and PUT answers with
  that name; the review step keeps the old service shape; and the gateway path
  (config.agents by name, then the registry) and the unknown-principal cases
  are covered through the real routes and /api/activity/models.