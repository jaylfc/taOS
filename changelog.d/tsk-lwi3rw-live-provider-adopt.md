### Fixed

- A model service that is added, changed or removed under Providers while taOS runs is used, or no longer used, at once. Before, the list of what each service offers and the order in which services stand in for each other were read at the start only: a new service was not found until the next restart, and a removed one was still tried.
  - The check whether a service answers and what it offers runs in the background after saving. A service that does not answer shows its error there after about ten seconds. Saving a cloud provider can still take a moment, as before: its list of models is read first when you add it without one, and on every change.
  - A service whose address or key you correct is tried again at once, not only after the pause of 30 seconds that follows a failure.
  - Nothing to set, no restart.
