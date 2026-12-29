### Fixed

- A model service that is added, changed or removed under Providers while taOS runs is used, or no longer used, at once. Before, the list of what each service offers and the order in which services stand in for each other were read at the start only: a new service was not found until the next restart, and a removed one was still tried.
  - Saving does not wait: the service is asked for its models right after, in the background. A service that does not answer shows its error there after about ten seconds.
  - Nothing to set, no restart.
