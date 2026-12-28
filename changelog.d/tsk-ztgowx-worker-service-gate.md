### Added

- A worker can host an image engine for the cluster. The controller reaches it over the link the worker already keeps open: ordinary calls go to the engine, and load, unload and status go to that engine's control point. If the link drops, the worker releases the graphics card after the grace period on the control block, and it keeps trying until the engine accepts. Service files added or removed while the worker is running show up on the next heartbeat, and a service that disappears or starts draining does not stop a picture that is already being made.
