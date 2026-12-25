### Added

- One switch per model: may its orb be shown on the screensavers of the owner's devices. `GET /api/activity/models` lists the models and `PUT /api/activity/models/{model}` flips the switch, for the signed-in owner only; each change is written to the governance trace and stays on this controller.
